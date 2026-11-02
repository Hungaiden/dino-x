from unittest.mock import MagicMock, patch

from app.models.enums import ProcessingStatusEnum
from app.models.post_image import PostImage
from scripts.process_all_images import parse_tokens, query_images, run_batch_process


def test_parse_tokens_cli():
    tokens = parse_tokens("token1, token2 , token3")
    assert tokens == ["token1", "token2", "token3"]


def test_parse_tokens_fallback_settings(monkeypatch):
    monkeypatch.delenv("DINOX_API_TOKENS", raising=False)
    with patch("scripts.process_all_images.settings") as mock_settings:
        mock_settings.DINOX_API_TOKENS = ""
        mock_settings.DINOX_API_TOKEN = "test_single_token"
        tokens = parse_tokens(None)
        assert tokens == ["test_single_token"]


def test_parse_tokens_fallback_multi_tokens(monkeypatch):
    monkeypatch.delenv("DINOX_API_TOKENS", raising=False)
    with patch("scripts.process_all_images.settings") as mock_settings:
        mock_settings.DINOX_API_TOKENS = "key1, key2"
        tokens = parse_tokens(None)
        assert tokens == ["key1", "key2"]


def test_query_images_logic():
    mock_db = MagicMock()
    mock_query = mock_db.query.return_value.join.return_value
    mock_query.filter.return_value.order_by.return_value.limit.return_value.all.return_value = [
        PostImage(
            id="11111111-1111-1111-1111-111111111111",
            processing_status=ProcessingStatusEnum.pending,
        )
    ]

    images = query_images(mock_db, limit=5, all_images=False, force=False)
    assert len(images) == 1
    mock_query.filter.assert_called()


def test_run_batch_process_dry_run():
    mock_image = MagicMock()
    mock_image.id = "mock-id-1"
    mock_image.processing_status.value = "pending"
    mock_image.post_id = "post-id-1"

    with patch("scripts.process_all_images.query_images", return_value=[mock_image]):
        with patch("scripts.process_all_images.SessionLocal"):
            result = run_batch_process(dry_run=True, tokens=["dummy_token"])
            assert result["total"] == 1
            assert result["success"] == 0


def test_run_batch_process_success():
    mock_image = MagicMock()
    mock_image.id = "mock-id-1"
    mock_image.post_id = "post-id-1"

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = MagicMock(title="Ví da nam")

    with patch("scripts.process_all_images.query_images", return_value=[mock_image]):
        with patch("scripts.process_all_images.SessionLocal", return_value=mock_db):
            with patch(
                "scripts.process_all_images.detection_service.process_single_image",
                return_value={
                    "status": "completed",
                    "objects": [{"label": "wallet", "confidence": 0.95}],
                },
            ):
                result = run_batch_process(
                    limit=1,
                    delay=0.0,
                    tokens=["dummy_token"],
                    dry_run=False,
                )
                assert result["total"] == 1
                assert result["success"] == 1
                assert result["objects_created"] == 1
