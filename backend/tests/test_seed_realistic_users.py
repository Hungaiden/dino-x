import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from app.core.security import verify_password
from scripts.seed_realistic_users import (
    DEFAULT_DEMO_PASSWORD,
    CardOCRRecord,
    ExistingUserRecord,
    PostRecord,
    build_realistic_email,
    build_seed_plan,
    normalize_vn_name,
    run_seed,
    slugify_vn,
    validate_seed_plan,
)


def _make_sample_dataset():
    base_time = datetime(2026, 10, 15, 9, 0, tzinfo=timezone.utc)

    existing_admin_id = uuid.uuid4()
    existing_user_id = uuid.uuid4()
    existing_users = [
        ExistingUserRecord(
            id=existing_admin_id,
            email="phmtinghia@gmail.com",
            full_name="Pham Nghia",
            role="admin",
            is_active=True,
            created_at=datetime(2026, 11, 28, 16, 0, tzinfo=timezone.utc),
        ),
        ExistingUserRecord(
            id=existing_user_id,
            email="hung@gmail.com",
            full_name="Bùi Hưng",
            role="user",
            is_active=True,
            created_at=datetime(2026, 11, 28, 16, 16, tzinfo=timezone.utc),
        ),
    ]

    posts: list[PostRecord] = []
    # 2 posts already assigned to existing users -> must remain untouched
    p_existing_lost = PostRecord(
        id=uuid.uuid4(),
        post_type="lost",
        status="resolved",
        user_id=existing_user_id,
        title="Mất ví cũ đã giải quyết",
        location_name="Quận 10, TP.HCM",
        created_at=base_time + timedelta(days=30),
    )
    p_existing_found = PostRecord(
        id=uuid.uuid4(),
        post_type="found",
        status="resolved",
        user_id=existing_admin_id,
        title="Nhặt ví cũ đã giải quyết",
        location_name="Quận 10, TP.HCM",
        created_at=base_time + timedelta(days=30, hours=2),
    )
    posts.extend([p_existing_lost, p_existing_found])

    # 3 OCR lost/found card pairs
    ocr_pairs = [
        ("NGUYỄN MINH QUÂN", "cccd", None, "Đường Nguyễn Trãi, TP.HCM"),
        (
            "TRẦN MINH HIẾU",
            "student_card",
            "Học viện Công nghệ Bưu chính Viễn thông",
            "Phòng học 602 - PTIT",
        ),
        ("TRẦN VĂN MINH", "cccd", None, "Đường Hoàng Văn Thụ, Tân Bình"),
    ]
    ocr_records: list[CardOCRRecord] = []
    gt_pairs: list[tuple[uuid.UUID, uuid.UUID]] = []
    match_pairs: list[tuple[uuid.UUID, uuid.UUID]] = []

    for idx, (holder, card_type, issuer, loc) in enumerate(ocr_pairs):
        lp = PostRecord(
            id=uuid.uuid4(),
            post_type="lost",
            status="active",
            user_id=None,
            title=f"Mất giấy tờ {holder}",
            location_name=loc,
            created_at=base_time + timedelta(days=idx + 1),
        )
        fp = PostRecord(
            id=uuid.uuid4(),
            post_type="found",
            status="active",
            user_id=None,
            title=f"Nhặt được giấy tờ {holder}",
            location_name=loc,
            created_at=base_time + timedelta(days=idx + 1, hours=3),
        )
        posts.extend([lp, fp])
        ocr_records.append(
            CardOCRRecord(post_id=lp.id, card_type=card_type, holder_name=holder, issuer_org=issuer)
        )
        ocr_records.append(
            CardOCRRecord(post_id=fp.id, card_type=card_type, holder_name=holder, issuer_org=issuer)
        )
        gt_pairs.append((lp.id, fp.id))
        match_pairs.append((lp.id, fp.id))

    # Duplicate OCR lost post for TRẦN VĂN MINH (same owner should own both lost CCCD posts)
    dup_lost = PostRecord(
        id=uuid.uuid4(),
        post_type="lost",
        status="active",
        user_id=None,
        title="Thất lạc thẻ căn cước cá nhân tại Tân Bình",
        location_name="Tân Bình, TP.HCM",
        created_at=base_time + timedelta(days=5),
    )
    posts.append(dup_lost)
    ocr_records.append(
        CardOCRRecord(
            post_id=dup_lost.id, card_type="cccd", holder_name="TRẦN VĂN MINH", issuer_org=None
        )
    )

    # 20 non-OCR lost/found pairs spanning real regions (PTIT, Bách Khoa, Q7, Thủ Đức, Hà Nội, Cần Thơ)
    locations = [
        "Phòng học 602 - PTIT",
        "Cổng Trường Đại học Bách khoa TP.HCM, Quận 10",
        "Trung tâm thương mại Crescent Mall, Quận 7",
        "Khuôn viên ĐH Công nghệ Thông tin, TP. Thủ Đức",
        "Tòa nhà Keangnam, Nam Từ Liêm, Hà Nội",
        "Bến Ninh Kiều, Cần Thơ",
        "Công viên Thống Nhất, Hà Nội",
        "Thư viện ĐH Bách khoa TP.HCM, Quận 10",
    ]
    for i in range(20):
        loc = locations[i % len(locations)]
        lp = PostRecord(
            id=uuid.uuid4(),
            post_type="lost",
            status="active",
            user_id=None,
            title=f"Mất vật dụng số {i + 1}",
            location_name=loc,
            created_at=base_time + timedelta(days=2 + i),
        )
        fp = PostRecord(
            id=uuid.uuid4(),
            post_type="found",
            status="active",
            user_id=None,
            title=f"Nhặt được vật dụng số {i + 1}",
            location_name=loc,
            created_at=base_time + timedelta(days=2 + i, hours=4),
        )
        posts.extend([lp, fp])
        gt_pairs.append((lp.id, fp.id))
        match_pairs.append((lp.id, fp.id))

    # Add cross-post match edges (many-to-many noise matches like real DB)
    lost_unassigned = [p.id for p in posts if p.post_type == "lost" and p.user_id is None]
    found_unassigned = [p.id for p in posts if p.post_type == "found" and p.user_id is None]
    for idx in range(min(15, len(lost_unassigned), len(found_unassigned) - 1)):
        match_pairs.append((lost_unassigned[idx], found_unassigned[idx + 1]))

    return existing_users, posts, gt_pairs, match_pairs, ocr_records


def test_vietnamese_name_normalization_and_email_generation():
    assert normalize_vn_name("NGUYỄN MINH ĐỨC") == "Nguyễn Minh Đức"
    assert normalize_vn_name("  đặng ngọc trâm ") == "Đặng Ngọc Trâm"
    assert slugify_vn("Đặng Ngọc Trâm") == "dang ngoc tram"

    import random

    used: set[str] = set()
    email_ptit = build_realistic_email(
        "Trần Minh Hiếu",
        used_emails=used,
        rng=random.Random(42),
        issuer_org="Học viện Công nghệ Bưu chính Viễn thông",
    )
    assert email_ptit.endswith("@stu.ptit.edu.vn")
    assert "minhhieu" in email_ptit

    email_regular = build_realistic_email(
        "Nguyễn Minh Quân", used_emails=used, rng=random.Random(42)
    )
    assert "@" in email_regular
    assert email_regular != email_ptit


def test_build_seed_plan_satisfies_all_invariants():
    existing_users, posts, gt_pairs, match_pairs, ocr_records = _make_sample_dataset()

    plan = build_seed_plan(
        existing_users=existing_users,
        posts=posts,
        ground_truth_pairs=gt_pairs,
        match_pairs=match_pairs,
        card_ocr_records=ocr_records,
        existing_report_count=0,
        include_reports=True,
        rng_seed=20261129,
    )

    # 1. Existing assigned posts must NOT be modified
    pre_assigned_ids = {p.id for p in posts if p.user_id is not None}
    unassigned_ids = {p.id for p in posts if p.user_id is None}
    assert set(plan.post_assignments.keys()) == unassigned_ids
    assert pre_assigned_ids.isdisjoint(plan.post_assignments.keys())

    # 2. Validation helper reports zero invariant violations (0 self-match, valid timestamps, valid users)
    violations = validate_seed_plan(plan, posts, gt_pairs + match_pairs)
    assert violations == []
    assert plan.stats["self_match_conflicts"] == 0

    # 3. Expected persona groups exist (admin, demo lost/found, OCR holders, hubs, locked users)
    groups = {u.persona_group for u in plan.new_users}
    assert {
        "admin_demo",
        "demo_lost",
        "demo_found",
        "ocr_holder",
        "regional_hub",
        "regular",
        "locked",
    }.issubset(groups)
    assert sum(1 for u in plan.new_users if not u.is_active) >= 3
    assert any(u.phone is None for u in plan.new_users if u.persona_group == "regular")

    # 4. Demo lost & demo found share ground truth pairs with distinct owners
    demo_lost_user = next(u for u in plan.new_users if u.persona_group == "demo_lost")
    demo_found_user = next(u for u in plan.new_users if u.persona_group == "demo_found")
    demo_gt_matches = [
        (lp, fp)
        for lp, fp in gt_pairs
        if plan.post_assignments.get(lp) == demo_lost_user.id
        and plan.post_assignments.get(fp) == demo_found_user.id
    ]
    assert len(demo_gt_matches) >= 4

    # 5. OCR card lost posts belong to matching holder name; found posts belong to different user
    post_map = {p.id: p for p in posts}
    tran_van_minh_lost_uids = set()
    for rec in ocr_records:
        p = post_map[rec.post_id]
        owner = plan.all_users_by_id[plan.post_assignments[p.id]]
        expected_name = normalize_vn_name(rec.holder_name or "")
        if p.post_type == "lost":
            assert owner.full_name == expected_name
            if expected_name == "Trần Văn Minh":
                tran_van_minh_lost_uids.add(owner.id)
        else:
            assert owner.full_name != expected_name
    assert len(tran_van_minh_lost_uids) == 1

    # 6. Reports generated with valid reasons, distinct reporter, and admin reviewer for dismissed
    assert len(plan.new_reports) == 8
    pending_cnt = sum(1 for r in plan.new_reports if r.status == "pending")
    dismissed_cnt = sum(1 for r in plan.new_reports if r.status == "dismissed")
    assert pending_cnt == 5
    assert dismissed_cnt == 3
    for r in plan.new_reports:
        post_owner_id = post_map[r.post_id].user_id or plan.post_assignments[r.post_id]
        assert r.reporter_id != post_owner_id
        if r.status == "dismissed":
            assert r.reviewed_by is not None
            assert plan.all_users_by_id[r.reviewed_by].role == "admin"
            assert r.reviewed_at is not None and r.reviewed_at >= r.created_at


def test_build_seed_plan_is_idempotent_on_second_run():
    existing_users, posts, gt_pairs, match_pairs, ocr_records = _make_sample_dataset()

    first_plan = build_seed_plan(
        existing_users=existing_users,
        posts=posts,
        ground_truth_pairs=gt_pairs,
        match_pairs=match_pairs,
        card_ocr_records=ocr_records,
        existing_report_count=0,
        include_reports=True,
        rng_seed=20261129,
    )

    # Simulate DB state after first_plan was applied
    updated_existing_users = list(existing_users) + [
        ExistingUserRecord(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            role=u.role,
            is_active=u.is_active,
            created_at=u.created_at,
        )
        for u in first_plan.new_users
    ]
    updated_posts = [
        PostRecord(
            id=p.id,
            post_type=p.post_type,
            status=p.status,
            user_id=p.user_id or first_plan.post_assignments[p.id],
            title=p.title,
            location_name=p.location_name,
            created_at=p.created_at,
        )
        for p in posts
    ]

    second_plan = build_seed_plan(
        existing_users=updated_existing_users,
        posts=updated_posts,
        ground_truth_pairs=gt_pairs,
        match_pairs=match_pairs,
        card_ocr_records=ocr_records,
        existing_report_count=len(first_plan.new_reports),
        include_reports=True,
        rng_seed=20261129,
    )

    assert second_plan.new_users == []
    assert second_plan.post_assignments == {}
    assert second_plan.new_reports == []


def test_run_seed_hashes_password_with_argon2_and_respects_dry_run():
    existing_users, posts, gt_pairs, match_pairs, ocr_records = _make_sample_dataset()
    mock_db = MagicMock()

    # Dry-run must NOT commit or add anything to session
    plan_dry = run_seed(
        mock_db,
        apply=False,
        include_reports=True,
        rng_seed=20261129,
        _preloaded=(existing_users, posts, gt_pairs, match_pairs, ocr_records, 0),
    )
    assert len(plan_dry.new_users) > 50
    mock_db.commit.assert_not_called()
    mock_db.add_all.assert_not_called()

    # Apply must hash password with Argon2id and commit once
    captured_added = []

    def _capture_add_all(objs):
        captured_added.extend(objs)

    mock_db.add_all.side_effect = _capture_add_all
    run_seed(
        mock_db,
        apply=True,
        include_reports=True,
        rng_seed=20261129,
        _preloaded=(existing_users, posts, gt_pairs, match_pairs, ocr_records, 0),
    )

    mock_db.commit.assert_called_once()
    user_models = [obj for obj in captured_added if hasattr(obj, "password_hash")]
    assert len(user_models) == len(plan_dry.new_users)
    assert verify_password(DEFAULT_DEMO_PASSWORD, user_models[0].password_hash)
    assert not verify_password("wrong-password", user_models[0].password_hash)
