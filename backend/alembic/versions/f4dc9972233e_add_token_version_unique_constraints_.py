"""add_token_version_unique_constraints_and_indexes

Revision ID: f4dc9972233e
Revises: d67750630f27
Create Date: 2026-12-04 19:26:36.541198

Idempotent migration ensuring token_version, unique constraints, and hot B-tree/HNSW
indexes exist on both existing Supabase DBs and fresh PostgreSQL instances without
dropping pre-existing production columns or indexes.
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f4dc9972233e"
down_revision: str | Sequence[str] | None = "d67750630f27"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Idempotently add token_version, unique constraints, and hot indexes."""
    # 1. Users: token_version for JWT revocation + case-insensitive email index
    op.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1"
    )
    op.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email_lower ON users (lower(email::text))"
    )

    # 2. Match results: unique (lost_post_id, found_post_id) + hot lookup indexes
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'uq_match_results_lost_found_post'
                  AND conrelid = 'match_results'::regclass
            ) THEN
                ALTER TABLE match_results
                    ADD CONSTRAINT uq_match_results_lost_found_post
                    UNIQUE (lost_post_id, found_post_id);
            END IF;
        END $$;
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_match_results_lost_post_id ON match_results (lost_post_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_match_results_found_post_id ON match_results (found_post_id)"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_match_results_status ON match_results (status)")

    # 3. Object embeddings: unique object_id + pgvector HNSW cosine index
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint
                WHERE conname = 'uq_object_embeddings_object_id'
                  AND conrelid = 'object_embeddings'::regclass
            ) THEN
                ALTER TABLE object_embeddings
                    ADD CONSTRAINT uq_object_embeddings_object_id
                    UNIQUE (object_id);
            END IF;
        END $$;
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_object_embeddings_object_id ON object_embeddings (object_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_object_embeddings_image_embedding_hnsw "
        "ON object_embeddings USING hnsw (image_embedding vector_cosine_ops)"
    )

    # 4. Posts / PostImages / DetectedObjects / PostReports hot filter & FK indexes
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_user_id ON posts (user_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_category_id ON posts (category_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_post_type ON posts (post_type)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_status ON posts (status)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_posts_created_at ON posts (created_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_post_images_post_id ON post_images (post_id)")
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_post_images_processing_status "
        "ON post_images (processing_status)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_detected_objects_post_id ON detected_objects (post_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_detected_objects_image_id ON detected_objects (image_id)"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_post_reports_status ON post_reports (status)")


def downgrade() -> None:
    """Safely drop indexes added by this revision."""
    op.execute("DROP INDEX IF EXISTS ix_posts_created_at")
    op.execute("DROP INDEX IF EXISTS ix_posts_status")
    op.execute("DROP INDEX IF EXISTS ix_posts_post_type")
