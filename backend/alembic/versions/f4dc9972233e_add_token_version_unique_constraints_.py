"""add_token_version_unique_constraints_and_indexes

Revision ID: f4dc9972233e
Revises: d67750630f27
Create Date: 2026-12-06 12:10:00.000000

Idempotent reconciliation migration matching live Supabase schema at revision f4dc9972233e.
Safe to run on both fresh databases and existing production Supabase databases.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f4dc9972233e"
down_revision: str | Sequence[str] | None = "d67750630f27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Idempotently add token_version, unique constraints, and performance indexes."""
    # 1. Users: token_version column & case-insensitive email unique index
    op.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email_lower ON users (lower(email))"
    )

    # 2. Posts indexes
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_user_id ON posts (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_category_id ON posts (category_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_post_type ON posts (post_type)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_status ON posts (status)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_created_at ON posts (created_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_lat_lng ON posts (latitude, longitude)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_posts_status_type_created_at "
        "ON posts (status, post_type, created_at)"
    )

    # 3. Post images indexes
    op.execute("CREATE INDEX IF NOT EXISTS ix_post_images_post_id ON post_images (post_id)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_post_images_processing_status "
        "ON post_images (processing_status)"
    )

    # 4. Detected objects indexes
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_detected_objects_post_id ON detected_objects (post_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_detected_objects_image_id ON detected_objects (image_id)"
    )

    # 5. Object embeddings unique constraint & index
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_object_embeddings_object_id "
        "ON object_embeddings (object_id)"
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_object_embeddings_object_id'
            ) THEN
                ALTER TABLE object_embeddings
                ADD CONSTRAINT uq_object_embeddings_object_id UNIQUE (object_id);
            END IF;
        END $$;
        """
    )

    # 6. Match results unique constraint & indexes
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_match_results_lost_post_id "
        "ON match_results (lost_post_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_match_results_found_post_id "
        "ON match_results (found_post_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_match_results_status ON match_results (status)"
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_match_results_lost_found_post'
            ) THEN
                ALTER TABLE match_results
                ADD CONSTRAINT uq_match_results_lost_found_post
                UNIQUE (lost_post_id, found_post_id);
            END IF;
        END $$;
        """
    )

    # 7. Post reports indexes & partial unique index on pending reports
    op.execute("CREATE INDEX IF NOT EXISTS ix_post_reports_post_id ON post_reports (post_id)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_post_reports_reporter_id ON post_reports (reporter_id)"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_post_reports_status ON post_reports (status)")
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_post_reports_pending_post_reporter "
        "ON post_reports (post_id, reporter_id) WHERE status = 'pending'"
    )


def downgrade() -> None:
    """Safely revert constraints and indexes added in f4dc9972233e."""
    op.execute("DROP INDEX IF EXISTS uq_post_reports_pending_post_reporter")
    op.execute("DROP INDEX IF EXISTS ix_post_reports_status")
    op.execute(
        "ALTER TABLE match_results DROP CONSTRAINT IF EXISTS uq_match_results_lost_found_post"
    )
    op.execute("DROP INDEX IF EXISTS ix_match_results_status")
    op.execute("DROP INDEX IF EXISTS ix_match_results_found_post_id")
    op.execute("DROP INDEX IF EXISTS ix_match_results_lost_post_id")
    op.execute(
        "ALTER TABLE object_embeddings DROP CONSTRAINT IF EXISTS uq_object_embeddings_object_id"
    )
    op.execute("DROP INDEX IF EXISTS ix_object_embeddings_object_id")
    op.execute("DROP INDEX IF EXISTS ix_detected_objects_image_id")
    op.execute("DROP INDEX IF EXISTS ix_detected_objects_post_id")
    op.execute("DROP INDEX IF EXISTS ix_post_images_processing_status")
    op.execute("DROP INDEX IF EXISTS ix_post_images_post_id")
    op.execute("DROP INDEX IF EXISTS ix_posts_status_type_created_at")
    op.execute("DROP INDEX IF EXISTS ix_posts_lat_lng")
    op.execute("DROP INDEX IF EXISTS ix_posts_created_at")
    op.execute("DROP INDEX IF EXISTS ix_posts_status")
    op.execute("DROP INDEX IF EXISTS ix_posts_post_type")
    op.execute("DROP INDEX IF EXISTS ix_posts_category_id")
    op.execute("DROP INDEX IF EXISTS ix_posts_user_id")
    op.execute("DROP INDEX IF EXISTS uq_users_email_lower")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS token_version")
