import hashlib
import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from scripts.supabase_backup import (
    compute_sha256,
    filter_restore_toc,
    parse_database_url,
    resolve_snapshot_dir,
    restore_storage_from_manifest,
    safe_local_object_path,
    sync_storage_bucket,
    verify_snapshot,
)


def test_parse_database_url_supabase_session_pooler():
    url = "postgresql+psycopg://postgres.myproj:p%40ss%2Fword@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres"
    info = parse_database_url(url)

    assert info.host == "aws-0-ap-northeast-1.pooler.supabase.com"
    assert info.port == 5432
    assert info.user == "postgres.myproj"
    assert info.password == "p@ss/word"
    assert info.dbname == "postgres"
    assert info.sslmode == "require"
    assert info.is_transaction_pooler is False


def test_parse_database_url_detects_transaction_pooler():
    url = "postgresql+psycopg://postgres.myproj:secret@aws-0-ap-southeast-1.pooler.supabase.com:6543/postgres"
    info = parse_database_url(url)

    assert info.port == 6543
    assert info.is_transaction_pooler is True


def test_parse_database_url_local_postgres():
    url = "postgresql://postgres:postgres@localhost/mydb"
    info = parse_database_url(url)

    assert info.host == "localhost"
    assert info.port == 5432
    assert info.dbname == "mydb"
    assert info.sslmode == "prefer"
    assert info.is_transaction_pooler is False


def test_filter_restore_toc_excludes_public_schema():
    raw_toc = "\n".join(
        [
            "; Archive created at 2026-11-28",
            "4; 2615 2200 SCHEMA - public pg_database_owner",
            "5; 2615 2200 COMMENT - SCHEMA public pg_database_owner",
            "1020; 1247 16390 TYPE public post_type_enum postgres",
            "215; 1259 16400 TABLE public posts postgres",
            "216; 1259 16401 TABLE public object_embeddings postgres",
            "3500; 0 16400 TABLE DATA public posts postgres",
        ]
    )
    filtered = filter_restore_toc(raw_toc)
    lines = filtered.splitlines()

    assert not any("SCHEMA - public" in line for line in lines)
    assert any("TYPE public post_type_enum" in line for line in lines)
    assert any("TABLE public posts" in line for line in lines)
    assert any("TABLE DATA public posts" in line for line in lines)


def test_safe_local_object_path_prevents_traversal(tmp_path: Path):
    base = tmp_path / "bucket"
    base.mkdir()

    ok_path = safe_local_object_path(base, "folder/image_01.jpg")
    assert ok_path == (base / "folder" / "image_01.jpg").resolve()

    with pytest.raises(ValueError):
        safe_local_object_path(base, "../escape.jpg")

    with pytest.raises(ValueError):
        safe_local_object_path(base, "/etc/passwd")


def test_sync_storage_incremental_skips_unchanged_files(tmp_path: Path):
    storage_dir = tmp_path / "storage" / "lost-and-found"
    storage_dir.mkdir(parents=True)

    existing_bytes = b"existing-image-bytes"
    existing_md5 = hashlib.md5(existing_bytes).hexdigest()
    (storage_dir / "keep.jpg").write_bytes(existing_bytes)

    new_bytes = b"brand-new-image-bytes"
    new_md5 = hashlib.md5(new_bytes).hexdigest()

    mock_client = MagicMock()
    mock_paginator = MagicMock()
    mock_paginator.paginate.return_value = [
        {
            "Contents": [
                {"Key": "keep.jpg", "Size": len(existing_bytes), "ETag": f'"{existing_md5}"'},
                {"Key": "new.jpg", "Size": len(new_bytes), "ETag": f'"{new_md5}"'},
            ]
        }
    ]
    mock_client.get_paginator.return_value = mock_paginator
    mock_client.get_object.return_value = {
        "Body": io.BytesIO(new_bytes),
        "ContentType": "image/jpeg",
    }

    manifest = sync_storage_bucket(
        s3_client=mock_client,
        bucket_name="lost-and-found",
        storage_root=tmp_path / "storage",
        endpoint="example.storage.supabase.co/storage/v1/s3",
        workers=2,
    )

    assert manifest["object_count"] == 2
    assert manifest["downloaded_count"] == 1
    assert manifest["skipped_count"] == 1
    assert (storage_dir / "new.jpg").read_bytes() == new_bytes
    mock_client.get_object.assert_called_once_with(Bucket="lost-and-found", Key="new.jpg")


def test_verify_snapshot_detects_valid_and_corrupted(tmp_path: Path):
    backup_root = tmp_path / "backups"
    snap_dir = backup_root / "snapshots" / "20261128_170000"
    snap_dir.mkdir(parents=True)
    storage_dir = backup_root / "storage" / "lost-and-found"
    storage_dir.mkdir(parents=True)

    dump_path = snap_dir / "db.dump"
    dump_path.write_bytes(b"PGDMP-fake-custom-dump")
    img_path = storage_dir / "item1.jpg"
    img_path.write_bytes(b"jpeg-bytes-1234")

    metadata = {
        "snapshot_id": "20261128_170000",
        "database": {
            "included": True,
            "dump_file": "db.dump",
            "dump_sha256": compute_sha256(dump_path),
            "dump_size_bytes": dump_path.stat().st_size,
        },
        "storage": {
            "included": True,
            "bucket": "lost-and-found",
            "manifest_file": "storage_manifest.json",
            "object_count": 1,
        },
    }
    (snap_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")

    manifest = {
        "bucket": "lost-and-found",
        "object_count": 1,
        "total_bytes": img_path.stat().st_size,
        "objects": [{"key": "item1.jpg", "size": img_path.stat().st_size, "etag": "abc"}],
    }
    (snap_dir / "storage_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    with patch("scripts.supabase_backup.list_dump_toc", return_value="215; TABLE public posts"):
        ok, issues = verify_snapshot(snap_dir, backup_root)
        assert ok is True
        assert issues == []

        # Corrupt db.dump
        dump_path.write_bytes(b"CORRUPTED")
        ok_corrupt, issues_corrupt = verify_snapshot(snap_dir, backup_root)
        assert ok_corrupt is False
        assert any("SHA-256" in issue for issue in issues_corrupt)

        # Fix db.dump, delete storage file
        dump_path.write_bytes(b"PGDMP-fake-custom-dump")
        img_path.unlink()
        ok_missing, issues_missing = verify_snapshot(snap_dir, backup_root)
        assert ok_missing is False
        assert any("item1.jpg" in issue for issue in issues_missing)


def test_resolve_snapshot_dir_latest_and_named(tmp_path: Path):
    snaps = tmp_path / "snapshots"
    (snaps / "20261127_100000").mkdir(parents=True)
    (snaps / "20261128_170000").mkdir(parents=True)

    assert resolve_snapshot_dir(tmp_path, "latest").name == "20261128_170000"
    assert resolve_snapshot_dir(tmp_path, "20261127_100000").name == "20261127_100000"

    with pytest.raises(FileNotFoundError):
        resolve_snapshot_dir(tmp_path, "nonexistent")


def test_restore_storage_skips_existing_unless_overwrite(tmp_path: Path):
    storage_dir = tmp_path / "storage" / "lost-and-found"
    storage_dir.mkdir(parents=True)
    (storage_dir / "already.jpg").write_bytes(b"12345")
    (storage_dir / "missing.jpg").write_bytes(b"67890")

    manifest = {
        "bucket": "lost-and-found",
        "objects": [
            {"key": "already.jpg", "size": 5, "content_type": "image/jpeg"},
            {"key": "missing.jpg", "size": 5, "content_type": "image/jpeg"},
        ],
    }

    mock_client = MagicMock()
    mock_paginator = MagicMock()
    mock_paginator.paginate.return_value = [{"Contents": [{"Key": "already.jpg", "Size": 5}]}]
    mock_client.get_paginator.return_value = mock_paginator

    stats = restore_storage_from_manifest(
        s3_client=mock_client,
        bucket_name="lost-and-found",
        storage_root=tmp_path / "storage",
        manifest=manifest,
        overwrite=False,
        dry_run=False,
        workers=2,
    )
    assert stats["uploaded"] == 1
    assert stats["skipped"] == 1
    assert mock_client.upload_file.call_count == 1

    mock_client.upload_file.reset_mock()
    stats_overwrite = restore_storage_from_manifest(
        s3_client=mock_client,
        bucket_name="lost-and-found",
        storage_root=tmp_path / "storage",
        manifest=manifest,
        overwrite=True,
        dry_run=False,
        workers=2,
    )
    assert stats_overwrite["uploaded"] == 2
    assert stats_overwrite["skipped"] == 0
    assert mock_client.upload_file.call_count == 2
