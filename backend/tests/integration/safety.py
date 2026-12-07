from urllib.parse import urlparse

from redis.connection import parse_url as parse_redis_url
from sqlalchemy.engine.url import make_url

_ALLOWED_TEST_DB_HOSTS = {"127.0.0.1", "localhost", "test-db", "postgres"}
_ALLOWED_TEST_REDIS_HOSTS = {"127.0.0.1", "localhost", "test-redis", "redis"}
_FORBIDDEN_HOST_TOKENS = ("supabase",)
_FORBIDDEN_REDIS_TOKENS = ("supabase", "upstash", "redislabs", "redis.cloud", "amazonaws", "azure")


def validate_test_database_url(raw_url: str) -> str:
    """
    Validate that TEST_DATABASE_URL points strictly to a local or CI ephemeral PostgreSQL test database.
    Prevents integration tests from ever running migrations or truncates against production Supabase.
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ValueError(
            "TEST_DATABASE_URL must be set explicitly before running integration tests."
        )

    lowered = cleaned.lower()
    if any(token in lowered for token in _FORBIDDEN_HOST_TOKENS):
        raise ValueError("Refusing to run integration tests against a Supabase database URL.")

    parsed = make_url(cleaned)
    driver = (parsed.drivername or "").lower()
    if not driver.startswith("postgresql"):
        raise ValueError(f"Integration tests require PostgreSQL, got driver '{parsed.drivername}'.")

    host = (parsed.host or "").lower()
    if host not in _ALLOWED_TEST_DB_HOSTS:
        raise ValueError(
            f"Refusing integration DB host '{parsed.host}'. Allowed hosts: {sorted(_ALLOWED_TEST_DB_HOSTS)}."
        )

    db_name = (parsed.database or "").lower()
    if "test" not in db_name:
        raise ValueError(
            f"Refusing integration DB '{parsed.database}': database name must contain 'test'."
        )

    return cleaned


def validate_test_redis_url(raw_url: str) -> str:
    """
    Validate that TEST_REDIS_URL points strictly to an isolated local or CI test Redis instance
    before integration fixtures execute `flushdb()`.
    Rejects remote/cloud hosts and default shared port 6379 DB 0 (unless host is dedicated `test-redis`).
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ValueError("TEST_REDIS_URL must be set to a dedicated test Redis URL.")

    lowered = cleaned.lower()
    if any(token in lowered for token in _FORBIDDEN_REDIS_TOKENS):
        raise ValueError("Refusing to flushdb() on a managed/cloud Redis URL.")

    parsed = urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"redis", "rediss"}:
        raise ValueError(
            f"Integration tests require redis:// or rediss:// URL, got '{parsed.scheme}'."
        )

    raw_path_db = (parsed.path or "").lstrip("/")
    if raw_path_db and not raw_path_db.isdigit():
        raise ValueError(f"Invalid Redis DB index '{raw_path_db}' in TEST_REDIS_URL.")

    # Dùng trực tiếp parser của redis-py để khớp 100% độ ưu tiên giữa path (/db) và query (?db=...)
    try:
        conn_kwargs = parse_redis_url(cleaned)
    except ValueError as err:
        raise ValueError(f"Invalid TEST_REDIS_URL '{cleaned}': {err}") from err

    host = str(conn_kwargs.get("host") or parsed.hostname or "").lower()
    if host not in _ALLOWED_TEST_REDIS_HOSTS:
        raise ValueError(
            f"Refusing integration Redis host '{host}'. Allowed hosts: {sorted(_ALLOWED_TEST_REDIS_HOSTS)}."
        )

    try:
        port = int(conn_kwargs.get("port") or 6379)
        db_index = int(conn_kwargs.get("db") or 0)
    except (TypeError, ValueError) as err:
        raise ValueError(f"Invalid Redis port/db in TEST_REDIS_URL: {cleaned!r}") from err

    if host != "test-redis" and port == 6379 and db_index == 0:
        raise ValueError(
            "Refusing to flushdb() on default shared Redis port 6379 DB 0. "
            "Use dedicated test port (e.g. :6389/0), host 'test-redis', or a non-zero DB index (e.g. /15)."
        )

    return cleaned
