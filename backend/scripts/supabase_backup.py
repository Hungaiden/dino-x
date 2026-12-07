#!/usr/bin/env python3
"""
CLI Backup & Restore Tool for Supabase (PostgreSQL + S3 Storage).

Usage:
    # 1. Full backup (Database + Storage):
    python scripts/supabase_backup.py backup

    # 2. Database-only or Storage-only backup:
    python scripts/supabase_backup.py backup --db-only
    python scripts/supabase_backup.py backup --storage-only

    # 3. List local backup snapshots:
    python scripts/supabase_backup.py list

    # 4. Verify integrity of a snapshot:
    python scripts/supabase_backup.py verify --snapshot latest

    # 5. Restore from a snapshot (dry-run first, then real restore):
    python scripts/supabase_backup.py restore --snapshot latest --dry-run
    python scripts/supabase_backup.py restore --snapshot latest
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import mimetypes
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import boto3
import psycopg
from botocore.client import Config

# Ensure backend root is on sys.path when executed directly
BACKEND_ROOT = Path(__file__).resolve().parent.parent
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings  # noqa: E402

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("supabase_backup")

DEFAULT_BACKUP_DIR = BACKEND_ROOT / "backups"
DEFAULT_PG_MAJOR = 17
EXCLUDED_PUBLIC_TABLES = ("public.spatial_ref_sys",)


@dataclass(frozen=True)
class DatabaseConnectionInfo:
    """Parsed PostgreSQL connection parameters extracted from DATABASE_URL."""

    host: str
    port: int
    user: str
    password: str
    dbname: str
    sslmode: str
    is_transaction_pooler: bool

    def to_psycopg_dsn(self) -> str:
        """Return a libpq-compatible key=value connection info string."""
        return (
            f"host={self.host} port={self.port} dbname={self.dbname} "
            f"user={self.user} password={self.password} sslmode={self.sslmode}"
        )

    def to_pg_env(self) -> dict[str, str]:
        """Return PostgreSQL PG* environment variables for pg_dump/pg_restore."""
        return {
            "PGHOST": self.host,
            "PGPORT": str(self.port),
            "PGUSER": self.user,
            "PGPASSWORD": self.password,
            "PGDATABASE": self.dbname,
            "PGSSLMODE": self.sslmode,
        }


def parse_database_url(url: str) -> DatabaseConnectionInfo:
    """Parse SQLAlchemy or libpq PostgreSQL URL into structured connection info."""
    normalized = re.sub(r"^postgresql\+[a-zA-Z0-9_]+://", "postgresql://", url.strip())
    parsed = urlparse(normalized)
    if parsed.scheme not in {"postgresql", "postgres"}:
        raise ValueError(f"Unsupported DATABASE_URL scheme: {parsed.scheme!r}")
    if not parsed.hostname:
        raise ValueError("DATABASE_URL is missing hostname")

    host = parsed.hostname
    port = parsed.port or 5432
    user = unquote(parsed.username or "postgres")
    password = unquote(parsed.password or "")
    dbname = (parsed.path or "/postgres").lstrip("/") or "postgres"

    query_params: dict[str, str] = {}
    if parsed.query:
        for pair in parsed.query.split("&"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                query_params[k] = unquote(v)

    default_ssl = "require" if "supabase" in host.lower() else "prefer"
    sslmode = query_params.get("sslmode", default_ssl)
    is_transaction_pooler = "pooler.supabase.com" in host.lower() and port == 6543

    return DatabaseConnectionInfo(
        host=host,
        port=port,
        user=user,
        password=password,
        dbname=dbname,
        sslmode=sslmode,
        is_transaction_pooler=is_transaction_pooler,
    )


def compute_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest of a file in streaming chunks."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def compute_md5(file_path: Path) -> str:
    """Compute MD5 hex digest of a file for single-part S3 ETag comparison."""
    hasher = hashlib.md5()
    with file_path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def safe_local_object_path(bucket_dir: Path, key: str) -> Path:
    """Resolve an S3 key inside bucket_dir while preventing path traversal."""
    if not key or key.startswith("/") or key.startswith("\\"):
        raise ValueError(f"Invalid S3 object key: {key!r}")
    resolved_base = bucket_dir.resolve()
    candidate = (resolved_base / key).resolve()
    try:
        candidate.relative_to(resolved_base)
    except ValueError as err:
        raise ValueError(f"Path traversal detected for S3 key: {key!r}") from err
    return candidate


def filter_restore_toc(raw_toc: str) -> str:
    """Remove `SCHEMA - public` entries from pg_restore TOC to avoid Supabase errors."""
    kept_lines: list[str] = []
    for line in raw_toc.splitlines():
        if re.search(r"\bSCHEMA\s+-\s+public\b", line):
            continue
        if re.search(r"\bCOMMENT\s+-\s+SCHEMA\s+public\b", line):
            continue
        kept_lines.append(line)
    return "\n".join(kept_lines) + "\n"


def _detect_local_pg_major(binary: str) -> int | None:
    """Return major version of a local pg_dump/pg_restore binary, or None if unavailable."""
    exe = shutil.which(binary)
    if not exe:
        return None
    try:
        res = subprocess.run([exe, "--version"], capture_output=True, text=True, check=True)
        match = re.search(r"(\d+)(?:\.\d+)?", res.stdout)
        return int(match.group(1)) if match else None
    except Exception:
        return None


def _run_pg_tool(
    binary: str,
    args: list[str],
    work_dir: Path,
    pg_env: dict[str, str] | None = None,
    pg_major: int = DEFAULT_PG_MAJOR,
    pg_image: str | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run pg_dump or pg_restore via compatible local binary or Docker postgres image."""
    local_major = _detect_local_pg_major(binary)
    env = os.environ.copy()
    if pg_env:
        env.update(pg_env)

    if local_major is not None and local_major >= pg_major:
        resolved_args = [arg.replace("/backup/", f"{work_dir.resolve()}/") for arg in args]
        cmd = [binary, *resolved_args]
        logger.debug("Running local %s", binary)
        return subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)

    docker_bin = shutil.which("docker")
    if not docker_bin:
        raise RuntimeError(
            f"Neither compatible local '{binary}' (>= v{pg_major}) nor 'docker' is installed."
        )

    image = pg_image or f"postgres:{pg_major}-alpine"
    cmd = [docker_bin, "run", "--rm"]

    if hasattr(os, "getuid") and hasattr(os, "getgid"):
        cmd.extend(["--user", f"{os.getuid()}:{os.getgid()}"])

    if pg_env and pg_env.get("PGHOST") in {"localhost", "127.0.0.1", "::1"}:
        cmd.extend(["--network", "host"])

    if pg_env:
        for key in pg_env:
            cmd.extend(["-e", key])

    cmd.extend(["-v", f"{work_dir.resolve()}:/backup", image, binary, *args])
    logger.info("Running %s via Docker image %s...", binary, image)
    return subprocess.run(cmd, env=env, capture_output=True, text=True, check=True)


def inspect_database_metadata(db_info: DatabaseConnectionInfo) -> dict[str, Any]:
    """Query PostgreSQL version, installed extensions, and public table row counts."""
    with psycopg.connect(db_info.to_psycopg_dsn(), connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT version()")
            version_str = cur.fetchone()[0]

            cur.execute("SHOW server_version_num")
            server_version_num = int(cur.fetchone()[0])
            server_major = server_version_num // 10000

            cur.execute(
                "SELECT extname, extnamespace::regnamespace::text FROM pg_extension ORDER BY extname"
            )
            extensions = [{"name": row[0], "schema": row[1]} for row in cur.fetchall()]

            cur.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"
            )
            tables: dict[str, int] = {}
            for (table_name,) in cur.fetchall():
                if f"public.{table_name}" in EXCLUDED_PUBLIC_TABLES:
                    continue
                cur.execute(f'SELECT count(*) FROM public."{table_name}"')
                tables[table_name] = int(cur.fetchone()[0])

    return {
        "server_version": version_str,
        "server_major": server_major,
        "extensions": extensions,
        "table_row_counts": tables,
    }


def backup_database(
    db_info: DatabaseConnectionInfo,
    snapshot_dir: Path,
    pg_image: str | None = None,
) -> dict[str, Any]:
    """Create a custom-format pg_dump of the `public` schema and return metadata."""
    if db_info.is_transaction_pooler:
        logger.warning(
            "⚠️  DATABASE_URL đang dùng Transaction Pooler (port 6543). "
            "pg_dump có thể lỗi — khuyến nghị dùng Session Pooler (port 5432) hoặc Direct Connection."
        )

    logger.info("Inspecting Supabase PostgreSQL metadata (%s:%s)...", db_info.host, db_info.port)
    meta = inspect_database_metadata(db_info)
    pg_major = meta["server_major"]
    logger.info(
        "Detected PostgreSQL %s (%d application tables in public schema).",
        pg_major,
        len(meta["table_row_counts"]),
    )

    dump_args = [
        "--format=custom",
        "--compress=6",
        "--schema=public",
        "--no-owner",
        "--no-privileges",
        "--no-comments",
    ]
    for excluded in EXCLUDED_PUBLIC_TABLES:
        dump_args.append(f"--exclude-table={excluded}")
    dump_args.append("--file=/backup/db.dump")

    try:
        _run_pg_tool(
            binary="pg_dump",
            args=dump_args,
            work_dir=snapshot_dir,
            pg_env=db_info.to_pg_env(),
            pg_major=pg_major,
            pg_image=pg_image,
        )
    except subprocess.CalledProcessError as err:
        raise RuntimeError(f"pg_dump failed:\n{err.stderr or err.stdout}") from err

    dump_path = snapshot_dir / "db.dump"
    if not dump_path.exists() or dump_path.stat().st_size == 0:
        raise RuntimeError("pg_dump completed but db.dump is missing or empty")

    dump_sha256 = compute_sha256(dump_path)
    dump_size = dump_path.stat().st_size
    logger.info("Database dump saved: %s (%.2f MB)", dump_path, dump_size / (1024 * 1024))

    return {
        "included": True,
        "host": db_info.host,
        "port": db_info.port,
        "dbname": db_info.dbname,
        "dump_file": "db.dump",
        "dump_size_bytes": dump_size,
        "dump_sha256": dump_sha256,
        **meta,
    }


def list_dump_toc(
    dump_path: Path,
    pg_major: int = DEFAULT_PG_MAJOR,
    pg_image: str | None = None,
) -> str:
    """List the Table of Contents of a PostgreSQL custom dump using pg_restore --list."""
    try:
        res = _run_pg_tool(
            binary="pg_restore",
            args=["--list", f"/backup/{dump_path.name}"],
            work_dir=dump_path.parent,
            pg_env=None,
            pg_major=pg_major,
            pg_image=pg_image,
        )
        return res.stdout
    except subprocess.CalledProcessError as err:
        raise RuntimeError(f"pg_restore --list failed:\n{err.stderr or err.stdout}") from err


def restore_database(
    db_info: DatabaseConnectionInfo,
    snapshot_dir: Path,
    metadata: dict[str, Any],
    dry_run: bool = False,
    pg_image: str | None = None,
) -> None:
    """Restore `public` schema from db.dump into target PostgreSQL database."""
    db_meta = metadata.get("database", {})
    dump_file = db_meta.get("dump_file", "db.dump")
    dump_path = snapshot_dir / dump_file
    if not dump_path.exists():
        raise FileNotFoundError(f"Dump file not found: {dump_path}")

    pg_major = int(db_meta.get("server_major", DEFAULT_PG_MAJOR))
    raw_toc = list_dump_toc(dump_path, pg_major=pg_major, pg_image=pg_image)
    filtered_toc = filter_restore_toc(raw_toc)

    toc_entries = [
        line for line in filtered_toc.splitlines() if line.strip() and not line.startswith(";")
    ]
    logger.info(
        "Prepared filtered restore TOC (%d entries; excluded SCHEMA - public).", len(toc_entries)
    )

    if dry_run:
        logger.info(
            "[DRY-RUN] Would restore %s to %s:%s/%s (%d TOC entries).",
            dump_path,
            db_info.host,
            db_info.port,
            db_info.dbname,
            len(toc_entries),
        )
        return

    # Ensure required extensions exist before restoring tables that reference vector/geometry
    logger.info("Ensuring required extensions (vector, postgis) exist on target DB...")
    with psycopg.connect(db_info.to_psycopg_dsn(), autocommit=True, connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector SCHEMA public")
            cur.execute("CREATE EXTENSION IF NOT EXISTS postgis SCHEMA public")

    toc_list_path = snapshot_dir / ".restore_toc.list"
    try:
        toc_list_path.write_text(filtered_toc, encoding="utf-8")
        restore_args = [
            "--clean",
            "--if-exists",
            "--no-owner",
            "--no-privileges",
            "--no-comments",
            "--use-list=/backup/.restore_toc.list",
            f"--dbname={db_info.dbname}",
            f"/backup/{dump_path.name}",
        ]
        res = _run_pg_tool(
            binary="pg_restore",
            args=restore_args,
            work_dir=snapshot_dir,
            pg_env=db_info.to_pg_env(),
            pg_major=pg_major,
            pg_image=pg_image,
        )
        if res.stderr.strip():
            logger.warning("pg_restore notices/warnings:\n%s", res.stderr.strip())
    except subprocess.CalledProcessError as err:
        raise RuntimeError(f"pg_restore failed:\n{err.stderr or err.stdout}") from err
    finally:
        if toc_list_path.exists():
            toc_list_path.unlink()

    logger.info("Database restore completed successfully.")


def create_s3_client(workers: int = 12) -> Any:
    """Create a boto3 S3 client configured from backend/.env settings."""
    protocol = "https" if settings.resolved_storage_secure else "http"
    endpoint_url = f"{protocol}://{settings.resolved_storage_endpoint}"
    return boto3.client(
        "s3",
        endpoint_url=endpoint_url,
        aws_access_key_id=settings.resolved_storage_access_key,
        aws_secret_access_key=settings.resolved_storage_secret_key,
        config=Config(
            signature_version="s3v4",
            max_pool_connections=max(workers + 4, 16),
        ),
        region_name=settings.resolved_storage_region,
    )


def _is_local_file_up_to_date(local_path: Path, expected_size: int, remote_etag: str) -> bool:
    """Return True if local file already matches remote size and single-part MD5 ETag."""
    if not local_path.exists():
        return False
    if local_path.stat().st_size != expected_size:
        return False
    clean_etag = remote_etag.strip('"')
    # Standard single-part S3 ETag is a 32-char lowercase hex MD5
    if re.fullmatch(r"[0-9a-fA-F]{32}", clean_etag):
        return compute_md5(local_path).lower() == clean_etag.lower()
    # Multipart ETag (contains '-'): size match is sufficient for immutable UUID uploads
    return True


def sync_storage_bucket(
    s3_client: Any,
    bucket_name: str,
    storage_root: Path,
    endpoint: str,
    workers: int = 12,
) -> dict[str, Any]:
    """Incrementally mirror all objects from an S3/Supabase bucket into local storage_root."""
    bucket_dir = storage_root / bucket_name
    bucket_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Listing objects in bucket '%s'...", bucket_name)
    remote_objects: list[dict[str, Any]] = []
    paginator = s3_client.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket_name):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if key.endswith("/"):
                continue
            remote_objects.append(
                {
                    "key": key,
                    "size": int(obj["Size"]),
                    "etag": str(obj.get("ETag", "")).strip('"'),
                    "last_modified": (
                        obj["LastModified"].isoformat() if obj.get("LastModified") else None
                    ),
                }
            )

    total_bytes = sum(item["size"] for item in remote_objects)
    logger.info(
        "Found %d objects (%.2f MB) in bucket '%s'. Syncing incrementally with %d workers...",
        len(remote_objects),
        total_bytes / (1024 * 1024),
        bucket_name,
        workers,
    )

    downloaded = 0
    skipped = 0
    manifest_objects: list[dict[str, Any]] = []

    def _process_object(obj_info: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        key = obj_info["key"]
        expected_size = obj_info["size"]
        etag = obj_info["etag"]
        local_path = safe_local_object_path(bucket_dir, key)

        if _is_local_file_up_to_date(local_path, expected_size, etag):
            guessed_type, _ = mimetypes.guess_type(key)
            return {**obj_info, "content_type": guessed_type or "application/octet-stream"}, False

        local_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = local_path.with_name(f"{local_path.name}.tmp")
        resp = s3_client.get_object(Bucket=bucket_name, Key=key)
        body = resp["Body"]
        with tmp_path.open("wb") as out_file:
            shutil.copyfileobj(body, out_file)
        tmp_path.replace(local_path)

        content_type = (
            resp.get("ContentType") or mimetypes.guess_type(key)[0] or "application/octet-stream"
        )
        return {**obj_info, "content_type": content_type}, True

    completed = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = [executor.submit(_process_object, obj) for obj in remote_objects]
        for future in as_completed(futures):
            entry, was_downloaded = future.result()
            manifest_objects.append(entry)
            if was_downloaded:
                downloaded += 1
            else:
                skipped += 1
            completed += 1
            if completed % 200 == 0 or completed == len(remote_objects):
                logger.info(
                    "Storage sync progress: %d/%d (downloaded=%d, skipped=%d)",
                    completed,
                    len(remote_objects),
                    downloaded,
                    skipped,
                )

    manifest_objects.sort(key=lambda item: item["key"])
    return {
        "bucket": bucket_name,
        "endpoint": endpoint,
        "object_count": len(manifest_objects),
        "total_bytes": total_bytes,
        "downloaded_count": downloaded,
        "skipped_count": skipped,
        "objects": manifest_objects,
    }


def restore_storage_from_manifest(
    s3_client: Any,
    bucket_name: str,
    storage_root: Path,
    manifest: dict[str, Any],
    overwrite: bool = False,
    dry_run: bool = False,
    workers: int = 8,
) -> dict[str, int]:
    """Upload backed-up objects listed in storage_manifest.json back to S3/Supabase Storage."""
    bucket_dir = storage_root / manifest.get("bucket", bucket_name)
    objects = manifest.get("objects", [])

    existing_sizes: dict[str, int] = {}
    if not overwrite:
        paginator = s3_client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=bucket_name):
            for obj in page.get("Contents", []):
                existing_sizes[obj["Key"]] = int(obj["Size"])

    to_upload: list[tuple[Path, dict[str, Any]]] = []
    skipped = 0
    missing_local = 0

    for item in objects:
        key = item["key"]
        expected_size = int(item["size"])
        local_path = safe_local_object_path(bucket_dir, key)
        if not local_path.exists():
            missing_local += 1
            logger.error("Missing local backup file for key: %s", key)
            continue

        if not overwrite and existing_sizes.get(key) == expected_size:
            skipped += 1
            continue
        to_upload.append((local_path, item))

    if missing_local > 0:
        raise FileNotFoundError(
            f"{missing_local} storage files referenced in manifest are missing locally."
        )

    if dry_run:
        logger.info(
            "[DRY-RUN] Storage restore: would upload %d objects, skip %d existing objects.",
            len(to_upload),
            skipped,
        )
        return {"uploaded": len(to_upload), "skipped": skipped}

    def _upload_one(pair: tuple[Path, dict[str, Any]]) -> None:
        local_path, item = pair
        content_type = (
            item.get("content_type")
            or mimetypes.guess_type(item["key"])[0]
            or "application/octet-stream"
        )
        s3_client.upload_file(
            str(local_path),
            bucket_name,
            item["key"],
            ExtraArgs={"ContentType": content_type},
        )

    uploaded = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
        futures = [executor.submit(_upload_one, pair) for pair in to_upload]
        for future in as_completed(futures):
            future.result()
            uploaded += 1
            if uploaded % 100 == 0 or uploaded == len(to_upload):
                logger.info("Storage restore progress: %d/%d uploaded", uploaded, len(to_upload))

    return {"uploaded": uploaded, "skipped": skipped}


def resolve_snapshot_dir(backup_root: Path, snapshot_id: str) -> Path:
    """Resolve 'latest' or a specific snapshot ID under backup_root/snapshots."""
    snapshots_root = backup_root / "snapshots"
    if not snapshots_root.exists():
        raise FileNotFoundError(f"No snapshots directory found at {snapshots_root}")

    if snapshot_id == "latest":
        candidates = sorted(p for p in snapshots_root.iterdir() if p.is_dir())
        if not candidates:
            raise FileNotFoundError(f"No snapshots available under {snapshots_root}")
        return candidates[-1]

    target = snapshots_root / snapshot_id
    if not target.is_dir():
        raise FileNotFoundError(f"Snapshot not found: {target}")
    return target


def verify_snapshot(
    snapshot_dir: Path,
    backup_root: Path,
    pg_image: str | None = None,
) -> tuple[bool, list[str]]:
    """Verify checksum, pg_restore TOC readability, and local storage files for a snapshot."""
    issues: list[str] = []
    meta_path = snapshot_dir / "metadata.json"
    if not meta_path.exists():
        return False, [f"Missing metadata.json in {snapshot_dir}"]

    metadata = json.loads(meta_path.read_text(encoding="utf-8"))

    db_meta = metadata.get("database", {})
    if db_meta.get("included"):
        dump_path = snapshot_dir / db_meta.get("dump_file", "db.dump")
        if not dump_path.exists():
            issues.append(f"Missing database dump file: {dump_path}")
        else:
            actual_sha = compute_sha256(dump_path)
            expected_sha = db_meta.get("dump_sha256")
            if expected_sha and actual_sha != expected_sha:
                issues.append(
                    f"Database dump SHA-256 mismatch: expected {expected_sha}, got {actual_sha}"
                )
            try:
                pg_major = int(db_meta.get("server_major", DEFAULT_PG_MAJOR))
                toc = list_dump_toc(dump_path, pg_major=pg_major, pg_image=pg_image)
                if not toc.strip():
                    issues.append("pg_restore --list returned empty TOC")
            except Exception as exc:
                issues.append(f"Failed to read dump TOC: {exc}")

    for storage_key, default_manifest in (
        ("storage", "storage_manifest.json"),
        ("private_storage", "storage_private_manifest.json"),
    ):
        storage_meta = metadata.get(storage_key, {})
        if storage_meta.get("included"):
            manifest_path = snapshot_dir / storage_meta.get("manifest_file", default_manifest)
            if not manifest_path.exists():
                issues.append(f"Missing {storage_key} manifest: {manifest_path}")
            else:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                bucket_name = manifest.get("bucket", storage_meta.get("bucket", ""))
                bucket_dir = backup_root / "storage" / bucket_name
                for obj in manifest.get("objects", []):
                    key = obj["key"]
                    expected_size = int(obj["size"])
                    local_path = safe_local_object_path(bucket_dir, key)
                    if not local_path.exists():
                        issues.append(f"Missing {storage_key} file ({bucket_name}): {key}")
                    elif local_path.stat().st_size != expected_size:
                        issues.append(
                            f"Storage file size mismatch for {bucket_name}/{key}: "
                            f"expected {expected_size}, got {local_path.stat().st_size}"
                        )

    return len(issues) == 0, issues


def cmd_backup(args: argparse.Namespace) -> int:
    backup_root = Path(args.output_dir).resolve()
    snapshot_id = datetime.now(timezone.utc).astimezone().strftime("%Y%m%d_%H%M%S")
    snapshot_dir = backup_root / "snapshots" / snapshot_id
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    include_db = not args.storage_only
    include_storage = not args.db_only

    metadata: dict[str, Any] = {
        "snapshot_id": snapshot_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "database": {"included": False},
        "storage": {"included": False},
        "private_storage": {"included": False},
    }

    try:
        if include_db:
            db_url = args.database_url or settings.DATABASE_URL
            db_info = parse_database_url(db_url)
            metadata["database"] = backup_database(
                db_info=db_info,
                snapshot_dir=snapshot_dir,
                pg_image=args.pg_image,
            )

        if include_storage:
            s3_client = create_s3_client(workers=args.workers)
            manifest = sync_storage_bucket(
                s3_client=s3_client,
                bucket_name=settings.resolved_storage_bucket,
                storage_root=backup_root / "storage",
                endpoint=settings.resolved_storage_endpoint,
                workers=args.workers,
            )
            manifest_path = snapshot_dir / "storage_manifest.json"
            manifest_path.write_text(
                json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            metadata["storage"] = {
                "included": True,
                "bucket": manifest["bucket"],
                "endpoint": manifest["endpoint"],
                "manifest_file": "storage_manifest.json",
                "object_count": manifest["object_count"],
                "total_bytes": manifest["total_bytes"],
                "downloaded_count": manifest["downloaded_count"],
                "skipped_count": manifest["skipped_count"],
            }

            private_bucket = settings.resolved_storage_private_bucket
            if private_bucket and private_bucket != settings.resolved_storage_bucket:
                priv_manifest = sync_storage_bucket(
                    s3_client=s3_client,
                    bucket_name=private_bucket,
                    storage_root=backup_root / "storage",
                    endpoint=settings.resolved_storage_endpoint,
                    workers=args.workers,
                )
                priv_manifest_path = snapshot_dir / "storage_private_manifest.json"
                priv_manifest_path.write_text(
                    json.dumps(priv_manifest, indent=2, ensure_ascii=False), encoding="utf-8"
                )
                metadata["private_storage"] = {
                    "included": True,
                    "bucket": priv_manifest["bucket"],
                    "endpoint": priv_manifest["endpoint"],
                    "manifest_file": "storage_private_manifest.json",
                    "object_count": priv_manifest["object_count"],
                    "total_bytes": priv_manifest["total_bytes"],
                    "downloaded_count": priv_manifest["downloaded_count"],
                    "skipped_count": priv_manifest["skipped_count"],
                }

        meta_path = snapshot_dir / "metadata.json"
        meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception:
        shutil.rmtree(snapshot_dir, ignore_errors=True)
        raise

    logger.info("✅ Backup completed! Snapshot ID: %s", snapshot_id)
    logger.info("   Location: %s", snapshot_dir)
    if include_db:
        db_m = metadata["database"]
        logger.info(
            "   Database: %.2f MB (%d tables)",
            db_m["dump_size_bytes"] / (1024 * 1024),
            len(db_m.get("table_row_counts", {})),
        )
    if include_storage:
        st_m = metadata["storage"]
        logger.info(
            "   Storage : %d files, %.2f MB (downloaded=%d, skipped=%d)",
            st_m["object_count"],
            st_m["total_bytes"] / (1024 * 1024),
            st_m["downloaded_count"],
            st_m["skipped_count"],
        )
        priv_m = metadata.get("private_storage", {})
        if priv_m.get("included"):
            logger.info(
                "   Private : %d files, %.2f MB (downloaded=%d, skipped=%d) [bucket=%s]",
                priv_m["object_count"],
                priv_m["total_bytes"] / (1024 * 1024),
                priv_m["downloaded_count"],
                priv_m["skipped_count"],
                priv_m.get("bucket", ""),
            )
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    backup_root = Path(args.output_dir).resolve()
    snapshots_root = backup_root / "snapshots"
    if not snapshots_root.exists():
        print(f"Chưa có bản backup nào tại {snapshots_root}")
        return 0

    snaps = sorted((p for p in snapshots_root.iterdir() if p.is_dir()), reverse=True)
    if not snaps:
        print(f"Chưa có bản backup nào tại {snapshots_root}")
        return 0

    print(f"Danh sách snapshots tại {snapshots_root}:")
    print("-" * 88)
    print(f"{'SNAPSHOT ID':<20} {'DB DUMP':<16} {'TABLES':<10} {'STORAGE':<26} {'CREATED AT'}")
    print("-" * 88)
    for snap in snaps:
        meta_path = snap / "metadata.json"
        if not meta_path.exists():
            print(f"{snap.name:<20} {'(invalid)':<16}")
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        db_m = meta.get("database", {})
        st_m = meta.get("storage", {})
        db_str = (
            f"{db_m.get('dump_size_bytes', 0) / (1024 * 1024):.2f} MB"
            if db_m.get("included")
            else "-"
        )
        tables_str = str(len(db_m.get("table_row_counts", {}))) if db_m.get("included") else "-"
        st_str = (
            f"{st_m.get('object_count', 0)} files ({st_m.get('total_bytes', 0) / (1024 * 1024):.1f} MB)"
            if st_m.get("included")
            else "-"
        )
        print(
            f"{snap.name:<20} {db_str:<16} {tables_str:<10} {st_str:<26} {meta.get('created_at', '')}"
        )
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    backup_root = Path(args.output_dir).resolve()
    snap_dir = resolve_snapshot_dir(backup_root, args.snapshot)
    logger.info("Verifying snapshot: %s", snap_dir.name)
    ok, issues = verify_snapshot(snap_dir, backup_root, pg_image=args.pg_image)
    if ok:
        logger.info("✅ Snapshot %s is VALID and complete.", snap_dir.name)
        return 0

    logger.error("❌ Snapshot %s FAILED verification (%d issues):", snap_dir.name, len(issues))
    for issue in issues[:20]:
        logger.error("   - %s", issue)
    if len(issues) > 20:
        logger.error("   ... and %d more issues.", len(issues) - 20)
    return 1


def cmd_restore(args: argparse.Namespace) -> int:
    backup_root = Path(args.output_dir).resolve()
    snap_dir = resolve_snapshot_dir(backup_root, args.snapshot)
    meta_path = snap_dir / "metadata.json"
    if not meta_path.exists():
        raise FileNotFoundError(f"Missing metadata.json in {snap_dir}")
    metadata = json.loads(meta_path.read_text(encoding="utf-8"))

    restore_db = (not args.storage_only) and bool(metadata.get("database", {}).get("included"))
    restore_public_storage = (not args.db_only) and bool(
        metadata.get("storage", {}).get("included")
    )
    restore_private_storage = (not args.db_only) and bool(
        metadata.get("private_storage", {}).get("included")
    )
    restore_storage = restore_public_storage or restore_private_storage

    if not restore_db and not restore_storage:
        logger.warning("Nothing to restore for snapshot %s with current flags.", snap_dir.name)
        return 0

    db_url = args.database_url or settings.DATABASE_URL
    db_info = parse_database_url(db_url) if restore_db else None

    if not args.dry_run and not args.yes:
        print("=" * 72)
        print("⚠️  CẢNH BÁO: THAO TÁC RESTORE SẼ GHI ĐÈ DỮ LIỆU HIỆN TẠI!")
        print(f"   Snapshot : {snap_dir.name}")
        if db_info:
            print(f"   Target DB: {db_info.host}:{db_info.port}/{db_info.dbname}")
        if restore_public_storage:
            print(
                f"   Storage  : {settings.resolved_storage_bucket} ({settings.resolved_storage_endpoint})"
            )
        if restore_private_storage:
            target_priv_bucket = settings.resolved_storage_private_bucket or metadata[
                "private_storage"
            ].get("bucket", "")
            print(f"   Private  : {target_priv_bucket} ({settings.resolved_storage_endpoint})")
        print("=" * 72)
        confirm = input("Nhập chính xác 'RESTORE' để tiếp tục: ").strip()
        if confirm != "RESTORE":
            logger.info("Đã hủy thao tác restore.")
            return 1

    if restore_db and db_info is not None:
        restore_database(
            db_info=db_info,
            snapshot_dir=snap_dir,
            metadata=metadata,
            dry_run=args.dry_run,
            pg_image=args.pg_image,
        )

    if restore_storage:
        s3_client = create_s3_client(workers=args.workers)
        if restore_public_storage:
            manifest_path = snap_dir / metadata["storage"].get(
                "manifest_file", "storage_manifest.json"
            )
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            stats = restore_storage_from_manifest(
                s3_client=s3_client,
                bucket_name=settings.resolved_storage_bucket,
                storage_root=backup_root / "storage",
                manifest=manifest,
                overwrite=args.overwrite_storage,
                dry_run=args.dry_run,
                workers=args.workers,
            )
            logger.info(
                "Public storage restore summary: uploaded=%d, skipped=%d",
                stats["uploaded"],
                stats["skipped"],
            )
        if restore_private_storage:
            priv_meta = metadata["private_storage"]
            priv_manifest_path = snap_dir / priv_meta.get(
                "manifest_file", "storage_private_manifest.json"
            )
            priv_manifest = json.loads(priv_manifest_path.read_text(encoding="utf-8"))
            target_priv_bucket = (
                settings.resolved_storage_private_bucket
                or priv_manifest.get("bucket")
                or priv_meta.get("bucket")
            )
            if not target_priv_bucket:
                raise RuntimeError(
                    "Snapshot includes private_storage, but STORAGE_PRIVATE_BUCKET is not configured."
                )
            priv_stats = restore_storage_from_manifest(
                s3_client=s3_client,
                bucket_name=target_priv_bucket,
                storage_root=backup_root / "storage",
                manifest=priv_manifest,
                overwrite=args.overwrite_storage,
                dry_run=args.dry_run,
                workers=args.workers,
            )
            logger.info(
                "Private storage restore summary (%s): uploaded=%d, skipped=%d",
                target_priv_bucket,
                priv_stats["uploaded"],
                priv_stats["skipped"],
            )

    logger.info("✅ Restore flow finished.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Backup & Restore Supabase PostgreSQL + S3 Storage"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # backup
    p_backup = subparsers.add_parser("backup", help="Backup database and/or storage from Supabase")
    p_backup.add_argument("--db-only", action="store_true", help="Only backup PostgreSQL database")
    p_backup.add_argument("--storage-only", action="store_true", help="Only backup S3 storage")
    p_backup.add_argument(
        "--output-dir", default=str(DEFAULT_BACKUP_DIR), help="Backup root folder"
    )
    p_backup.add_argument(
        "--workers", type=int, default=12, help="Parallel storage download workers"
    )
    p_backup.add_argument("--database-url", default=None, help="Override DATABASE_URL")
    p_backup.add_argument("--pg-image", default=None, help="Override Docker postgres image")
    p_backup.set_defaults(func=cmd_backup)

    # list
    p_list = subparsers.add_parser("list", help="List available local backup snapshots")
    p_list.add_argument("--output-dir", default=str(DEFAULT_BACKUP_DIR), help="Backup root folder")
    p_list.set_defaults(func=cmd_list)

    # verify
    p_verify = subparsers.add_parser("verify", help="Verify integrity of a local backup snapshot")
    p_verify.add_argument("--snapshot", default="latest", help="Snapshot ID or 'latest'")
    p_verify.add_argument(
        "--output-dir", default=str(DEFAULT_BACKUP_DIR), help="Backup root folder"
    )
    p_verify.add_argument("--pg-image", default=None, help="Override Docker postgres image")
    p_verify.set_defaults(func=cmd_verify)

    # restore
    p_restore = subparsers.add_parser(
        "restore", help="Restore database and/or storage from snapshot"
    )
    p_restore.add_argument("--snapshot", default="latest", help="Snapshot ID or 'latest'")
    p_restore.add_argument(
        "--db-only", action="store_true", help="Only restore PostgreSQL database"
    )
    p_restore.add_argument("--storage-only", action="store_true", help="Only restore S3 storage")
    p_restore.add_argument(
        "--overwrite-storage",
        action="store_true",
        help="Re-upload storage files even if already present with matching size",
    )
    p_restore.add_argument(
        "--dry-run", action="store_true", help="Preview restore without mutating"
    )
    p_restore.add_argument(
        "--yes", action="store_true", help="Skip interactive confirmation prompt"
    )
    p_restore.add_argument(
        "--output-dir", default=str(DEFAULT_BACKUP_DIR), help="Backup root folder"
    )
    p_restore.add_argument("--workers", type=int, default=8, help="Parallel storage upload workers")
    p_restore.add_argument("--database-url", default=None, help="Override target DATABASE_URL")
    p_restore.add_argument("--pg-image", default=None, help="Override Docker postgres image")
    p_restore.set_defaults(func=cmd_restore)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
