from sqlalchemy.engine.url import make_url

_ALLOWED_TEST_DB_HOSTS = {"127.0.0.1", "localhost", "test-db", "postgres"}
_FORBIDDEN_HOST_TOKENS = ("supabase",)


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
