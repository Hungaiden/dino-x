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
        """
        DO $$
        DECLARE
            dup_email TEXT;
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_indexes WHERE indexname = 'uq_users_email_lower'
            ) THEN
                SELECT lower(email) INTO dup_email
                FROM users
                GROUP BY lower(email)
                HAVING COUNT(*) > 1
                LIMIT 1;
                IF dup_email IS NOT NULL THEN
                    RAISE EXCEPTION
                        'Cannot create uq_users_email_lower: duplicate case-insensitive email found (%). Please resolve duplicate user accounts before migrating.',
                        dup_email;
                END IF;
                CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email));
            END IF;
        END $$;
        """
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
        "CREATE INDEX IF NOT EXISTS ix_object_embeddings_object_id ON object_embeddings (object_id)"
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_object_embeddings_object_id'
            ) THEN
                DELETE FROM object_embeddings oe
                USING (
                    SELECT id
                    FROM (
                        SELECT
                            id,
                            ROW_NUMBER() OVER (
                                PARTITION BY object_id
                                ORDER BY created_at DESC NULLS LAST, id DESC
                            ) AS rn
                        FROM object_embeddings
                        WHERE object_id IS NOT NULL
                    ) ranked
                    WHERE ranked.rn > 1
                ) dups
                WHERE oe.id = dups.id;

                ALTER TABLE object_embeddings
                ADD CONSTRAINT uq_object_embeddings_object_id UNIQUE (object_id);
            END IF;
        END $$;
        """
    )

    # 6. Match results unique constraint & indexes
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_match_results_lost_post_id ON match_results (lost_post_id)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_match_results_found_post_id ON match_results (found_post_id)"
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_match_results_status ON match_results (status)")
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_constraint WHERE conname = 'uq_match_results_lost_found_post'
            ) THEN
                -- Gộp dữ liệu nghiệp vụ (xác nhận 2 chiều & ghi chú đối soát) từ các hàng trùng vào hàng giữ lại trước khi xóa
                WITH ranked AS (
                    SELECT
                        id,
                        lost_post_id,
                        found_post_id,
                        status,
                        COALESCE(lost_confirmed, FALSE) AS lost_confirmed,
                        COALESCE(found_confirmed, FALSE) AS found_confirmed,
                        confirmed_at,
                        NULLIF(BTRIM(COALESCE(verification_note, '')), '') AS clean_note,
                        ROW_NUMBER() OVER (
                            PARTITION BY lost_post_id, found_post_id
                            ORDER BY
                                CASE
                                    WHEN status = 'confirmed' THEN 0
                                    WHEN COALESCE(lost_confirmed, FALSE) OR COALESCE(found_confirmed, FALSE) THEN 1
                                    WHEN status = 'pending' THEN 2
                                    ELSE 3
                                END ASC,
                                total_score DESC NULLS LAST,
                                created_at DESC NULLS LAST,
                                id DESC
                        ) AS rn
                    FROM match_results
                    WHERE lost_post_id IS NOT NULL AND found_post_id IS NOT NULL
                ),
                merged AS (
                    SELECT
                        lost_post_id,
                        found_post_id,
                        BOOL_OR(lost_confirmed) AS any_lost_confirmed,
                        BOOL_OR(found_confirmed) AS any_found_confirmed,
                        MIN(confirmed_at) AS earliest_confirmed_at,
                        (ARRAY_AGG(clean_note ORDER BY rn ASC) FILTER (WHERE clean_note IS NOT NULL))[1] AS best_note
                    FROM ranked
                    GROUP BY lost_post_id, found_post_id
                    HAVING COUNT(*) > 1
                )
                UPDATE match_results mr
                SET
                    lost_confirmed = merged.any_lost_confirmed,
                    found_confirmed = merged.any_found_confirmed,
                    status = CASE
                        WHEN mr.status = 'pending' AND merged.any_lost_confirmed AND merged.any_found_confirmed
                            THEN 'confirmed'
                        ELSE mr.status
                    END,
                    confirmed_at = CASE
                        WHEN mr.confirmed_at IS NOT NULL THEN mr.confirmed_at
                        WHEN merged.earliest_confirmed_at IS NOT NULL THEN merged.earliest_confirmed_at
                        WHEN merged.any_lost_confirmed AND merged.any_found_confirmed THEN NOW()
                        ELSE NULL
                    END,
                    verification_note = COALESCE(
                        NULLIF(BTRIM(COALESCE(mr.verification_note, '')), ''),
                        merged.best_note
                    )
                FROM ranked w
                JOIN merged
                    ON merged.lost_post_id = w.lost_post_id
                    AND merged.found_post_id = w.found_post_id
                WHERE w.rn = 1 AND mr.id = w.id;

                DELETE FROM match_results mr
                USING (
                    SELECT id
                    FROM (
                        SELECT
                            id,
                            ROW_NUMBER() OVER (
                                PARTITION BY lost_post_id, found_post_id
                                ORDER BY
                                    CASE
                                        WHEN status = 'confirmed' THEN 0
                                        WHEN COALESCE(lost_confirmed, FALSE) OR COALESCE(found_confirmed, FALSE) THEN 1
                                        WHEN status = 'pending' THEN 2
                                        ELSE 3
                                    END ASC,
                                    total_score DESC NULLS LAST,
                                    created_at DESC NULLS LAST,
                                    id DESC
                            ) AS rn
                        FROM match_results
                        WHERE lost_post_id IS NOT NULL AND found_post_id IS NOT NULL
                    ) ranked
                    WHERE ranked.rn > 1
                ) dups
                WHERE mr.id = dups.id;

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
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_indexes WHERE indexname = 'uq_post_reports_pending_post_reporter'
            ) THEN
                -- Gộp nội dung chi tiết từ báo cáo pending trùng nếu bản giữ lại chưa có details
                WITH ranked AS (
                    SELECT
                        id,
                        post_id,
                        reporter_id,
                        NULLIF(BTRIM(COALESCE(details, '')), '') AS clean_details,
                        ROW_NUMBER() OVER (
                            PARTITION BY post_id, reporter_id
                            ORDER BY created_at ASC NULLS LAST, id ASC
                        ) AS rn
                    FROM post_reports
                    WHERE status = 'pending' AND post_id IS NOT NULL AND reporter_id IS NOT NULL
                ),
                merged AS (
                    SELECT
                        post_id,
                        reporter_id,
                        (ARRAY_AGG(clean_details ORDER BY rn ASC) FILTER (WHERE clean_details IS NOT NULL))[1] AS best_details
                    FROM ranked
                    GROUP BY post_id, reporter_id
                    HAVING COUNT(*) > 1
                )
                UPDATE post_reports pr
                SET details = COALESCE(
                    NULLIF(BTRIM(COALESCE(pr.details, '')), ''),
                    merged.best_details
                )
                FROM ranked w
                JOIN merged
                    ON merged.post_id = w.post_id
                    AND merged.reporter_id = w.reporter_id
                WHERE w.rn = 1 AND pr.id = w.id;

                DELETE FROM post_reports pr
                USING (
                    SELECT id
                    FROM (
                        SELECT
                            id,
                            ROW_NUMBER() OVER (
                                PARTITION BY post_id, reporter_id
                                ORDER BY created_at ASC NULLS LAST, id ASC
                            ) AS rn
                        FROM post_reports
                        WHERE status = 'pending' AND post_id IS NOT NULL AND reporter_id IS NOT NULL
                    ) ranked
                    WHERE ranked.rn > 1
                ) dups
                WHERE pr.id = dups.id;

                CREATE UNIQUE INDEX uq_post_reports_pending_post_reporter
                ON post_reports (post_id, reporter_id) WHERE status = 'pending';
            END IF;
        END $$;
        """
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
