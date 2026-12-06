import pytest

from tests.integration.safety import validate_test_database_url


def test_validate_test_database_url_accepts_local_and_ci_test_urls():
    assert (
        validate_test_database_url(
            "postgresql+psycopg://postgres:postgres@127.0.0.1:5439/timlai_test"
        )
        == "postgresql+psycopg://postgres:postgres@127.0.0.1:5439/timlai_test"
    )
    assert (
        validate_test_database_url(
            "postgresql+psycopg://postgres:postgres@localhost:5432/lostfound_test"
        )
        == "postgresql+psycopg://postgres:postgres@localhost:5432/lostfound_test"
    )
    assert (
        validate_test_database_url(
            "postgresql+psycopg://postgres:postgres@postgres:5432/timlai_test"
        )
        == "postgresql+psycopg://postgres:postgres@postgres:5432/timlai_test"
    )


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "sqlite:///./test.db",
        "postgresql+psycopg://postgres:secret@db.abcxyz.supabase.co:5432/postgres",
        "postgresql+psycopg://postgres:secret@aws-0-ap-southeast-1.pooler.supabase.com:6543/timlai_test",
        "postgresql+psycopg://postgres:postgres@127.0.0.1:5439/postgres",
        "postgresql+psycopg://postgres:postgres@35.247.153.110:5432/timlai_test",
    ],
)
def test_validate_test_database_url_rejects_unsafe_or_remote_urls(bad_url: str):
    with pytest.raises(ValueError):
        validate_test_database_url(bad_url)
