from __future__ import annotations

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
