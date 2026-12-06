from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException

from app.ai.embedding.clip_embedder import (
    _DEFAULT_CACHE_DIR,
    ClipEmbedder,
    resolve_fastembed_cache_dir,
)
from gdino_service import server as gdino_server
from ocr_service import server as ocr_server

REPO_ROOT = Path(__file__).resolve().parents[2]


class _FakeURLResponse:
    def __init__(self, payload: bytes, fail_after_first_chunk: bool = False):
        self._buf = io.BytesIO(payload)
        self._fail_after_first = fail_after_first_chunk
        self._reads = 0

    def read(self, size: int = -1) -> bytes:
        self._reads += 1
        if self._fail_after_first and self._reads > 1:
            raise OSError("network interrupted")
        return self._buf.read(size)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_clip_embedder_respects_fastembed_cache_path(monkeypatch, tmp_path):
    custom_cache = tmp_path / "fastembed-cache"
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(custom_cache))

    assert resolve_fastembed_cache_dir() == custom_cache
    embedder = ClipEmbedder()
    assert embedder.cache_dir == custom_cache

    monkeypatch.delenv("FASTEMBED_CACHE_PATH", raising=False)
    assert resolve_fastembed_cache_dir() == _DEFAULT_CACHE_DIR
    assert ClipEmbedder().cache_dir == _DEFAULT_CACHE_DIR


def test_gdino_health_returns_503_until_model_loaded():
    prev_inferencer = getattr(gdino_server.app.state, "inferencer", None)
    try:
        gdino_server.app.state.inferencer = None
        with pytest.raises(HTTPException) as exc_info:
            gdino_server.health_check()
        assert exc_info.value.status_code == 503

        gdino_server.app.state.inferencer = object()
        payload = gdino_server.health_check()
        assert payload["status"] == "ok"
        assert payload["model_loaded"] is True
    finally:
        gdino_server.app.state.inferencer = prev_inferencer


def test_ocr_health_returns_503_until_model_loaded():
    prev_rapid = getattr(ocr_server.app.state, "rapid_ocr", None)
    try:
        ocr_server.app.state.rapid_ocr = None
        with pytest.raises(HTTPException) as exc_info:
            ocr_server.health_check()
        assert exc_info.value.status_code == 503

        ocr_server.app.state.rapid_ocr = object()
        payload = ocr_server.health_check()
        assert payload["status"] == "ok"
        assert payload["rapidocr_loaded"] is True
    finally:
        ocr_server.app.state.rapid_ocr = prev_rapid


def test_gdino_ensure_checkpoint_exists_atomic_download_and_cleanup(monkeypatch, tmp_path):
    ckpt = tmp_path / gdino_server.DEFAULT_CKPT_FILENAME

    # 1. Disabled auto-download raises FileNotFoundError
    monkeypatch.setenv("GDINO_AUTO_DOWNLOAD", "false")
    with pytest.raises(FileNotFoundError):
        gdino_server.ensure_checkpoint_exists(str(ckpt))

    # 2. Download failure removes partial .tmp file
    monkeypatch.setenv("GDINO_AUTO_DOWNLOAD", "true")
    with (
        patch.object(
            gdino_server.urllib.request,
            "urlopen",
            return_value=_FakeURLResponse(b"partial-data", fail_after_first_chunk=True),
        ),
        pytest.raises(OSError, match="network interrupted"),
    ):
        gdino_server.ensure_checkpoint_exists(str(ckpt))

    tmp_file = ckpt.with_suffix(ckpt.suffix + ".tmp")
    assert not ckpt.exists()
    assert not tmp_file.exists()

    # 3. Successful download atomically replaces .tmp -> target
    with patch.object(
        gdino_server.urllib.request,
        "urlopen",
        return_value=_FakeURLResponse(b"valid-weights-bytes"),
    ):
        resolved = gdino_server.ensure_checkpoint_exists(str(ckpt))

    assert Path(resolved) == ckpt
    assert ckpt.read_bytes() == b"valid-weights-bytes"
    assert not tmp_file.exists()


def test_infra_configs_for_issue16():
    compose_text = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "image: timlai-backend:latest" in compose_text
    assert "image: timlai-worker:latest" in compose_text
    assert "Worker.all" in compose_text

    nginx_text = (REPO_ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    assert "client_max_body_size 110m;" in nginx_text
    assert "X-Content-Type-Options" in nginx_text
    assert "X-Frame-Options" in nginx_text
    assert "Cache-Control" in nginx_text
    assert "location = /index.html" in nginx_text
    assert "location /assets/" in nginx_text

    gitignore_text = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in gitignore_text
    assert "!.env.example" in gitignore_text
