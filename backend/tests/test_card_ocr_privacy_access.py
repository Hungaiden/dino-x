import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.ai.ocr.card_parser import OCRLine, parse_card_ocr_lines
from app.api import dependencies
from app.main import app
from app.models.enums import PostStatusEnum, PostTypeEnum, ProcessingStatusEnum
from app.services.ocr_service import ocr_service
from app.services.post_service import post_service


def _fake_user(*, role: str = "user", user_id: uuid.UUID | None = None):
    return SimpleNamespace(
        id=user_id or uuid.uuid4(),
        role=role,
        is_active=True,
        full_name="Tester",
    )


def _fake_card_post(*, user_id: uuid.UUID, is_card: bool = True):
    cat_id = uuid.uuid4()
    return SimpleNamespace(
        id=uuid.uuid4(),
        user_id=user_id,
        title="Nhặt được thẻ sinh viên PTIT" if is_card else "Nhặt được ví da đen",
        description="Nhặt được ở cổng trường",
        post_type=PostTypeEnum.found,
        status=PostStatusEnum.active,
        category_id=cat_id,
        location_name="Cổng trường",
        latitude=21.0,
        longitude=105.8,
        radius_meters=300.0,
        route_points=None,
        event_time=None,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )


def _mock_db_for_detail(post, *, owner, cat, img, obj, ocr_rec):
    db = MagicMock()

    def _query_side_effect(model_or_col):
        q = MagicMock()
        name = getattr(model_or_col, "__name__", str(model_or_col))
        if name == "Post":
            q.filter.return_value.first.return_value = post
        elif name == "Category":
            q.filter.return_value.first.return_value = cat
        elif name == "PostImage":
            q.filter.return_value.order_by.return_value.all.return_value = [img]
        elif "ObjectEmbedding" in str(model_or_col):
            q.filter.return_value.all.return_value = [(obj.id,)]
        return q

    db.query.side_effect = _query_side_effect
    return db


def test_get_post_detail_hides_card_ocr_and_card_auto_description_from_non_owners():
    owner_id = uuid.uuid4()
    owner = _fake_user(user_id=owner_id)
    stranger = _fake_user()
    admin = _fake_user(role="admin")
    card_post = _fake_card_post(user_id=owner_id, is_card=True)
    cat = SimpleNamespace(
        id=card_post.category_id, name="documents", name_vi="Giấy tờ / Thẻ", icon="id-card"
    )
    img = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=card_post.id,
        original_url="private://posts/card.jpg",
        blurred_url="https://cdn.example/blurred_card.jpg",
        thumbnail_url=None,
        display_order=0,
        is_primary=True,
        processing_status=ProcessingStatusEnum.completed,
    )
    obj = SimpleNamespace(
        id=uuid.uuid4(),
        post_id=card_post.id,
        image_id=img.id,
        label="student card",
        confidence=0.9,
        bbox=[10.0, 10.0, 300.0, 200.0],
        crop_image_url="private://crops/card.jpg",
        auto_description="[Thẻ sinh viên] | Chủ thẻ: LÊ THỊ THANH HIỀN | Mã số: 151A140823",
        is_primary=True,
        created_at=datetime.now(timezone.utc),
    )
    ocr_rec = SimpleNamespace(
        id=uuid.uuid4(),
        object_id=obj.id,
        post_id=card_post.id,
        card_type="student_card",
        holder_name="LÊ THỊ THANH HIỀN",
        holder_name_norm="le thi thanh hien",
        card_number_masked="151A140823",
        card_number_last4="0823",
        issuer_org="Trường Đại học Văn Hiến",
        issuer_org_norm="truong dai hoc van hien",
        birth_or_expiry="02/09/1997",
        raw_ocr_text="LÊ THỊ THANH HIỀN\nMSSV: 151A140823",
        ocr_confidence=0.90,
        extracted_metadata=None,
        created_at=datetime.now(timezone.utc),
    )

    with (
        patch("app.services.post_service.user_repo.get", return_value=owner),
        patch("app.services.post_service.detected_object_repo.get_by_post_id", return_value=[obj]),
        patch("app.services.post_service.card_ocr_repo.get_by_post_id", return_value=[ocr_rec]),
        patch("app.services.post_service.ai_job_queue.get_post_job_status", return_value=None),
    ):
        for viewer in (None, stranger):
            db = _mock_db_for_detail(
                card_post, owner=owner, cat=cat, img=img, obj=obj, ocr_rec=ocr_rec
            )
            detail = post_service.get_post_detail(db, card_post.id, current_user=viewer)
            assert detail["has_card_ocr"] is True
            assert detail["card_ocr_results"] == []
            assert detail["detected_objects"][0]["auto_description"] is None

        for privileged in (owner, admin):
            db = _mock_db_for_detail(
                card_post, owner=owner, cat=cat, img=img, obj=obj, ocr_rec=ocr_rec
            )
            detail = post_service.get_post_detail(db, card_post.id, current_user=privileged)
            assert detail["has_card_ocr"] is True
            assert len(detail["card_ocr_results"]) == 1
            assert detail["card_ocr_results"][0].card_number_masked == "151A140823"
            assert detail["detected_objects"][0]["auto_description"] is not None


def test_get_post_ocr_results_enforces_owner_or_admin_on_active_posts():
    owner_id = uuid.uuid4()
    owner = _fake_user(user_id=owner_id)
    stranger = _fake_user()
    admin = _fake_user(role="admin")
    active_post = _fake_card_post(user_id=owner_id, is_card=True)

    mock_db = MagicMock()
    mock_db.query.return_value.filter.return_value.first.return_value = active_post

    with pytest.raises(PermissionError):
        ocr_service.get_post_ocr_results(mock_db, active_post.id, current_user=None)

    with pytest.raises(PermissionError):
        ocr_service.get_post_ocr_results(mock_db, active_post.id, current_user=stranger)

    app.dependency_overrides[dependencies.get_db] = lambda: mock_db
    try:
        client = TestClient(app)

        app.dependency_overrides[dependencies.get_optional_current_user] = lambda: None
        assert client.get(f"/api/ocr/posts/{active_post.id}").status_code == 403

        app.dependency_overrides[dependencies.get_optional_current_user] = lambda: stranger
        assert client.get(f"/api/ocr/posts/{active_post.id}").status_code == 403

        for allowed in (owner, admin):
            app.dependency_overrides[dependencies.get_optional_current_user] = lambda u=allowed: u
            with patch("app.services.ocr_service.card_ocr_repo.get_by_post_id", return_value=[]):
                resp = client.get(f"/api/ocr/posts/{active_post.id}")
            assert resp.status_code == 200
    finally:
        app.dependency_overrides.clear()


def test_student_card_parser_ignores_training_type_and_program_headers_for_holder_name():
    vanhien_lines = [
        OCRLine("TRƯỜNG ĐẠI HỌC VĂN HIẾN", 0.90),
        OCRLine("THẺ SINH VIÊN", 0.90),
        OCRLine("LÊ THỊ THANH HIỀN", 0.89),
        OCRLine("NGÀY SINH: 02/09/1997", 0.91),
        OCRLine("KHOA: NN & VHNN", 0.88),
        OCRLine("KHÓA HỌC: 2015-2019.", 0.89),
        OCRLine("LOẠI HÌNH ĐẢO TẠO: CHÍNH QUY", 0.93),
        OCRLine("MSSV: 151A140823", 0.90),
    ]
    vh = parse_card_ocr_lines(vanhien_lines, post_title="Tôi nhặt được thẻ sinh viên")
    assert vh.holder_name == "LÊ THỊ THANH HIỀN"

    ba_lines = [
        OCRLine("NGÂN HÀNG NHÀ NƯỚC VIỆT NAM", 0.96),
        OCRLine("HỌC VIỆN NGÂN HÀNG", 0.90),
        OCRLine("THẺ SINH VIÊN", 0.91),
        OCRLine("CHƯƠNG TRÌNH CHẤT LƯƠNG CAO", 0.94),
        OCRLine("9704187324019109138", 0.92),
        OCRLine("Nguyễn Minh Hiếu", 0.91),
        OCRLine("ngày sinh:07/02/2006", 0.90),
        OCRLine("27A4011836", 0.92),
    ]
    ba = parse_card_ocr_lines(ba_lines, post_title="test1")
    assert ba.holder_name == "Nguyễn Minh Hiếu"
