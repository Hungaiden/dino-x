import uuid
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.api import dependencies
from app.main import app


def _admin_user() -> MagicMock:
    user = MagicMock()
    user.id = uuid.uuid4()
    user.email = "admin@timlai.io.vn"
    user.role = "admin"
    user.is_active = True
    return user


def test_embeddings_stats_returns_summary():
    mock_db = MagicMock()
    expected = {
        "model_name": "Qdrant/clip-ViT-B-32-vision",
        "total_detected_objects": 12,
        "embedded_objects": 10,
        "missing_embeddings": 2,
    }
    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_admin] = _admin_user
    try:
        client = TestClient(app)
        with patch("app.api.routes.embeddings.embedding_service.get_stats", return_value=expected):
            resp = client.get("/api/embeddings/stats")
        assert resp.status_code == 200
        assert resp.json() == expected
    finally:
        app.dependency_overrides.clear()


def test_generate_embedding_handles_success_404_and_error():
    mock_db = MagicMock()
    object_id = uuid.uuid4()
    expected = {
        "object_id": str(object_id),
        "embedding_id": str(uuid.uuid4()),
        "model_name": "Qdrant/clip-ViT-B-32-vision",
        "dim": 512,
        "status": "created",
    }

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_admin] = _admin_user
    try:
        client = TestClient(app)
        with patch(
            "app.api.routes.embeddings.embedding_service.embed_by_object_id",
            return_value=expected,
        ) as mock_embed:
            ok_resp = client.post(f"/api/embeddings/generate/{object_id}?force_recompute=true")
            assert ok_resp.status_code == 200
            assert ok_resp.json()["dim"] == 512
            assert mock_embed.call_args.kwargs["force_recompute"] is True

        with patch(
            "app.api.routes.embeddings.embedding_service.embed_by_object_id",
            side_effect=LookupError("missing"),
        ):
            not_found_resp = client.post(f"/api/embeddings/generate/{object_id}")
            assert not_found_resp.status_code == 404

        with patch(
            "app.api.routes.embeddings.embedding_service.embed_by_object_id",
            side_effect=RuntimeError("storage error"),
        ):
            err_resp = client.post(f"/api/embeddings/generate/{object_id}")
            assert err_resp.status_code == 500
            mock_db.rollback.assert_called_once()
    finally:
        app.dependency_overrides.clear()


def test_backfill_and_get_object_embedding_routes():
    mock_db = MagicMock()
    object_id = uuid.uuid4()
    backfill_summary = {
        "total": 2,
        "embedded": 2,
        "skipped": 0,
        "failed": 0,
        "errors": [],
        "limit": 25,
    }
    emb_payload = {
        "embedding_id": str(uuid.uuid4()),
        "object_id": str(object_id),
        "model_name": "Qdrant/clip-ViT-B-32-vision",
        "dim": 512,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "preview": [0.1, 0.2, 0.3],
    }

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    app.dependency_overrides[dependencies.get_current_admin] = _admin_user
    try:
        client = TestClient(app)
        with patch(
            "app.api.routes.embeddings.embedding_service.backfill_missing_embeddings",
            return_value=backfill_summary,
        ) as mock_backfill:
            resp = client.post("/api/embeddings/backfill?limit=25&force_recompute=true")
            assert resp.status_code == 200
            assert resp.json()["embedded"] == 2
            assert mock_backfill.call_args.kwargs["limit"] == 25
            assert mock_backfill.call_args.kwargs["force_recompute"] is True

        assert client.post("/api/embeddings/backfill?limit=0").status_code == 422

        with patch(
            "app.api.routes.embeddings.embedding_service.get_object_embedding",
            return_value=emb_payload,
        ) as mock_get:
            get_ok = client.get(f"/api/embeddings/object/{object_id}?include_vector=true")
            assert get_ok.status_code == 200
            assert get_ok.json()["dim"] == 512
            assert mock_get.call_args.kwargs["include_vector"] is True

        with patch(
            "app.api.routes.embeddings.embedding_service.get_object_embedding",
            side_effect=LookupError("missing"),
        ):
            get_404 = client.get(f"/api/embeddings/object/{object_id}")
            assert get_404.status_code == 404
    finally:
        app.dependency_overrides.clear()
