from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import UniqueConstraint

from app.models.detected_object import DetectedObject
from app.models.match_result import MatchResult
from app.models.object_embedding import ObjectEmbedding
from app.models.post import Post
from app.models.post_image import PostImage
from app.models.post_report import PostReport
from app.models.user import User

BACKEND_ROOT = Path(__file__).resolve().parents[1]


def test_alembic_script_directory_has_linear_head_at_f4dc9972233e():
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    script = ScriptDirectory.from_config(cfg)

    heads = script.get_heads()
    assert len(heads) == 1
    assert heads == ["ca34123e11f7"]

    rev = script.get_revision("f4dc9972233e")
    assert rev is not None
    assert rev.down_revision == "d67750630f27"

    notif_rev = script.get_revision("ca34123e11f7")
    assert notif_rev is not None
    assert notif_rev.down_revision == "f4dc9972233e"


def test_alembic_env_escapes_percent_in_database_url():
    env_source = (BACKEND_ROOT / "alembic" / "env.py").read_text(encoding="utf-8")
    assert 'replace("%", "%%")' in env_source or "replace('%', '%%')" in env_source

    cfg = Config()
    raw_url = "postgresql+psycopg://user:p%25ss%40word@db.example.com:5432/postgres"
    cfg.set_main_option("sqlalchemy.url", raw_url.replace("%", "%%"))
    assert cfg.get_main_option("sqlalchemy.url") == raw_url


def test_orm_models_declare_expected_constraints_and_indexes():
    assert "token_version" in User.__table__.columns

    mr_uq_names = {
        c.name for c in MatchResult.__table__.constraints if isinstance(c, UniqueConstraint)
    }
    assert "uq_match_results_lost_found_post" in mr_uq_names
    mr_idx_cols = {tuple(col.name for col in idx.columns) for idx in MatchResult.__table__.indexes}
    assert ("lost_post_id",) in mr_idx_cols
    assert ("found_post_id",) in mr_idx_cols
    assert ("status",) in mr_idx_cols

    oe_uq_names = {
        c.name for c in ObjectEmbedding.__table__.constraints if isinstance(c, UniqueConstraint)
    }
    assert "uq_object_embeddings_object_id" in oe_uq_names
    oe_idx_cols = {
        tuple(col.name for col in idx.columns) for idx in ObjectEmbedding.__table__.indexes
    }
    assert ("object_id",) in oe_idx_cols

    post_idx_cols = {tuple(col.name for col in idx.columns) for idx in Post.__table__.indexes}
    for col_name in ("user_id", "category_id", "post_type", "status", "created_at"):
        assert (col_name,) in post_idx_cols

    pi_idx_cols = {tuple(col.name for col in idx.columns) for idx in PostImage.__table__.indexes}
    assert ("post_id",) in pi_idx_cols
    assert ("processing_status",) in pi_idx_cols

    do_idx_cols = {
        tuple(col.name for col in idx.columns) for idx in DetectedObject.__table__.indexes
    }
    assert ("post_id",) in do_idx_cols
    assert ("image_id",) in do_idx_cols

    pr_idx_cols = {tuple(col.name for col in idx.columns) for idx in PostReport.__table__.indexes}
    assert ("post_id",) in pr_idx_cols
    assert ("reporter_id",) in pr_idx_cols
    assert ("status",) in pr_idx_cols
