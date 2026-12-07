import pytest

from tests.integration.safety import validate_test_database_url, validate_test_redis_url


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


@pytest.mark.parametrize(
    "good_redis_url",
    [
        "redis://127.0.0.1:6389/0",
        "redis://localhost:6389/0",
        "redis://127.0.0.1:6379/15",
        "redis://127.0.0.1:6379/0?db=15",
        "redis://localhost:6379/2",
        "redis://test-redis:6379/0",
        "redis://redis:6379/9",
    ],
)
def test_validate_test_redis_url_accepts_isolated_test_urls(good_redis_url: str):
    assert validate_test_redis_url(good_redis_url) == good_redis_url


@pytest.mark.parametrize(
    "bad_redis_url",
    [
        "",
        "   ",
        "http://127.0.0.1:6389/0",
        "redis://127.0.0.1:6379/0",
        "redis://127.0.0.1:6379/15?db=0",
        "redis://localhost:6379/15?db=0",
        "redis://localhost:6379/0",
        "redis://localhost:6379",
        "redis://redis:6379/0",
        "rediss://default:secret@my-cache.upstash.io:6379/0",
        "redis://10.0.0.25:6389/1",
        "redis://127.0.0.1:6389/notanumber",
        "redis://127.0.0.1:6389/15?db=notanumber",
    ],
)
def test_validate_test_redis_url_rejects_shared_or_remote_urls(bad_redis_url: str):
    with pytest.raises(ValueError):
        validate_test_redis_url(bad_redis_url)
