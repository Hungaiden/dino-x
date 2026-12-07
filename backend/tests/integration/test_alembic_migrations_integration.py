from __future__ import annotations

import uuid

import pytest
from sqlalchemy import inspect, text

from alembic import command
from tests.integration.conftest import build_alembic_config, ensure_required_extensions


@pytest.mark.integration
def test_alembic_upgrade_head_on_clean_postgres_database(
    integration_engine,
    test_urls: tuple[str, str],
):
    db_url, _ = test_urls

    # Recreate clean public schema while keeping PostGIS / pgvector extensions intact
    with integration_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    ensure_required_extensions(integration_engine)

    command.upgrade(build_alembic_config(db_url), "head")

    inspector = inspect(integration_engine)
    tables = set(inspector.get_table_names())
    expected_tables = {
        "alembic_version",
        "users",
        "categories",
        "posts",
        "post_images",
        "detected_objects",
        "object_embeddings",
        "card_ocr_results",
        "match_results",
        "notifications",
        "post_reports",
        "ground_truths",
    }
    assert expected_tables.issubset(tables)

    user_cols = {col["name"] for col in inspector.get_columns("users")}
    assert "token_version" in user_cols

    post_image_cols = {col["name"] for col in inspector.get_columns("post_images")}
    assert "blurred_url" in post_image_cols

    mr_unique_names = {c["name"] for c in inspector.get_unique_constraints("match_results")}
    assert "uq_match_results_lost_found_post" in mr_unique_names

    oe_unique_names = {c["name"] for c in inspector.get_unique_constraints("object_embeddings")}
    assert "uq_object_embeddings_object_id" in oe_unique_names


@pytest.mark.integration
def test_alembic_upgrade_f4dc9972233e_deduplicates_and_merges_legacy_rows(
    integration_engine,
    test_urls: tuple[str, str],
):
    db_url, _ = test_urls
    cfg = build_alembic_config(db_url)

    with integration_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    ensure_required_extensions(integration_engine)

    # Upgrade to the revision immediately before f4dc9972233e (no UNIQUE constraints yet)
    command.upgrade(cfg, "d67750630f27")

    u1, u2 = uuid.uuid4(), uuid.uuid4()
    lost_id, found_id = uuid.uuid4(), uuid.uuid4()
    img_id, obj_id = uuid.uuid4(), uuid.uuid4()
    with integration_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO users (id, email, password_hash, full_name, role, is_active) "
                "VALUES (:u1, 'a@test.local', 'h1', 'User A', 'user', true), "
                "       (:u2, 'b@test.local', 'h2', 'User B', 'user', true)"
            ),
            {"u1": u1, "u2": u2},
        )
        conn.execute(
            text(
                "INSERT INTO posts (id, user_id, post_type, title, status) "
                "VALUES (:lp, :u1, 'lost', 'Mất ví', 'active'), "
                "       (:fp, :u2, 'found', 'Nhặt ví', 'active')"
            ),
            {"lp": lost_id, "fp": found_id, "u1": u1, "u2": u2},
        )
        conn.execute(
            text(
                "INSERT INTO post_images (id, post_id, original_url, processing_status) "
                "VALUES (:img, :lp, 'private://x.jpg', 'completed')"
            ),
            {"img": img_id, "lp": lost_id},
        )
        conn.execute(
            text(
                "INSERT INTO detected_objects (id, post_id, image_id, label, confidence, is_primary) "
                "VALUES (:obj, :lp, :img, 'wallet', 0.9, true)"
            ),
            {"obj": obj_id, "lp": lost_id, "img": img_id},
        )
        # Duplicate object_embeddings for same object_id
        conn.execute(
            text("INSERT INTO object_embeddings (id, object_id) VALUES (:e1, :obj), (:e2, :obj)"),
            {"e1": uuid.uuid4(), "e2": uuid.uuid4(), "obj": obj_id},
        )
        # Duplicate match_results with business confirmation & note split across 2 rows
        conn.execute(
            text(
                "INSERT INTO match_results "
                "(id, lost_post_id, found_post_id, total_score, status, lost_confirmed, found_confirmed, verification_note) "
                "VALUES (:m1, :lp, :fp, 0.90, 'pending', true, false, NULL), "
                "       (:m2, :lp, :fp, 0.70, 'pending', false, true, 'Trong ví có thẻ SV')"
            ),
            {"m1": uuid.uuid4(), "m2": uuid.uuid4(), "lp": lost_id, "fp": found_id},
        )
        # Duplicate pending post_reports for same (post_id, reporter_id), details only on 2nd row
        conn.execute(
            text(
                "INSERT INTO post_reports (id, post_id, reporter_id, reason, details, status) "
                "VALUES (:r1, :lp, :u2, 'spam', NULL, 'pending'), "
                "       (:r2, :lp, :u2, 'spam', 'Chi tiết báo cáo trùng', 'pending')"
            ),
            {"r1": uuid.uuid4(), "r2": uuid.uuid4(), "lp": lost_id, "u2": u2},
        )

    # Upgrade to head MUST deduplicate, merge business data, and succeed!
    command.upgrade(cfg, "head")

    with integration_engine.connect() as conn:
        emb_count = conn.execute(
            text("SELECT COUNT(*) FROM object_embeddings WHERE object_id = :obj"),
            {"obj": obj_id},
        ).scalar_one()
        assert emb_count == 1

        mr_rows = conn.execute(
            text(
                "SELECT status, lost_confirmed, found_confirmed, verification_note "
                "FROM match_results WHERE lost_post_id = :lp AND found_post_id = :fp"
            ),
            {"lp": lost_id, "fp": found_id},
        ).fetchall()
        assert len(mr_rows) == 1
        assert mr_rows[0][0] == "confirmed"
        assert mr_rows[0][1] is True
        assert mr_rows[0][2] is True
        assert mr_rows[0][3] == "Trong ví có thẻ SV"

        rep_rows = conn.execute(
            text(
                "SELECT details FROM post_reports "
                "WHERE post_id = :lp AND reporter_id = :u2 AND status = 'pending'"
            ),
            {"lp": lost_id, "u2": u2},
        ).fetchall()
        assert len(rep_rows) == 1
        assert rep_rows[0][0] == "Chi tiết báo cáo trùng"
