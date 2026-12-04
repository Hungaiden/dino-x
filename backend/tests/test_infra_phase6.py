"""Phase 6 tests for infrastructure, ClipEmbedder cache path, and AI service health checks."""

from pathlib import Path

import pytest
from fastapi import HTTPException

from app.ai.embedding.clip_embedder import ClipEmbedder, resolve_fastembed_cache_dir


def test_clip_embedder_respects_fastembed_cache_path_env(monkeypatch, tmp_path):
    custom_cache = tmp_path / "custom-fastembed"
    monkeypatch.setenv("FASTEMBED_CACHE_PATH", str(custom_cache))

    resolved = resolve_fastembed_cache_dir()
    embedder = ClipEmbedder()

    assert resolved == custom_cache
    assert embedder.cache_dir == custom_cache


def test_clip_embedder_falls_back_when_env_unset(monkeypatch):
    monkeypatch.delenv("FASTEMBED_CACHE_PATH", raising=False)

    resolved = resolve_fastembed_cache_dir()

    assert isinstance(resolved, Path)
    assert resolved.parts[-2:] == (".cache", "fastembed")


def test_gdino_health_check_returns_503_when_model_unloaded(monkeypatch):
    from gdino_service import server as gdino_server

    monkeypatch.setattr(gdino_server.app.state, "inferencer", None, raising=False)
    with pytest.raises(HTTPException) as exc:
        gdino_server.health_check()
    assert exc.value.status_code == 503

    monkeypatch.setattr(gdino_server.app.state, "inferencer", object(), raising=False)
    payload = gdino_server.health_check()
    assert payload["status"] == "ok"
    assert payload["model_loaded"] is True


def test_ocr_health_check_returns_503_when_rapidocr_unloaded(monkeypatch):
    from ocr_service import server as ocr_server

    monkeypatch.setattr(ocr_server.app.state, "rapid_ocr", None, raising=False)
    with pytest.raises(HTTPException) as exc:
        ocr_server.health_check()
    assert exc.value.status_code == 503

    monkeypatch.setattr(ocr_server.app.state, "rapid_ocr", object(), raising=False)
    payload = ocr_server.health_check()
    assert payload["status"] == "ok"
    assert payload["rapidocr_loaded"] is True
