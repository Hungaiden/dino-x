import base64
import os
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient


def _load_gdino_module():
    import importlib

    return importlib.import_module("gdino_service.server")


def test_gdino_prepare_image_file_blocks_ssrf_and_local_paths_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("GDINO_ALLOW_REMOTE_URLS", raising=False)
    monkeypatch.delenv("GDINO_ALLOW_LOCAL_PATHS", raising=False)
    mod = _load_gdino_module()

    # 1. Chặn remote URL (SSRF tới metadata / nội bộ / Internet)
    with pytest.raises(ValueError):
        mod._prepare_image_file("http://169.254.169.254/latest/meta-data/")

    with pytest.raises(ValueError):
        mod._prepare_image_file("https://internal.service.local/secret")

    # 2. Chặn đọc tệp local tồn tại trên đĩa
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("TOP_SECRET", encoding="utf-8")
    with pytest.raises(ValueError):
        mod._prepare_image_file(str(secret_file))


def test_gdino_prepare_image_file_accepts_base64_and_enforces_15mb_limit(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("GDINO_ALLOW_REMOTE_URLS", raising=False)
    monkeypatch.delenv("GDINO_ALLOW_LOCAL_PATHS", raising=False)
    mod = _load_gdino_module()

    # 1. Base64 data URI hợp lệ -> tạo temp file chứa đúng bytes
    payload = b"\xff\xd8\xff\xe0fake-jpeg-data"
    data_uri = "data:image/jpeg;base64," + base64.b64encode(payload).decode("ascii")
    tmp_path, is_temp = mod._prepare_image_file(data_uri)
    try:
        assert is_temp is True
        assert os.path.exists(tmp_path)
        assert Path(tmp_path).read_bytes() == payload
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    # 2. Quá giới hạn 15 MB -> raise ValueError
    assert mod.MAX_IMAGE_BYTES == 15 * 1024 * 1024
    oversized_b64 = base64.b64encode(b"a" * (mod.MAX_IMAGE_BYTES + 16)).decode("ascii")
    with pytest.raises(ValueError):
        mod._prepare_image_file(f"data:image/jpeg;base64,{oversized_b64}")


def test_gdino_detect_endpoint_returns_400_on_blocked_url_and_cleans_temp_file_on_error(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("GDINO_ALLOW_REMOTE_URLS", raising=False)
    monkeypatch.delenv("GDINO_ALLOW_LOCAL_PATHS", raising=False)
    mod = _load_gdino_module()

    seen_temp_paths: list[str] = []

    def _failing_inferencer(*, inputs: str, **kwargs):
        seen_temp_paths.append(inputs)
        raise RuntimeError("boom during inference")

    fake_infer = MagicMock(side_effect=_failing_inferencer)
    mod.app.state.inferencer = fake_infer
    try:
        client = TestClient(mod.app, raise_server_exceptions=False)

        # 1. Truyền URL bị chặn -> trả HTTP 400 (không phải 500)
        resp_bad = client.post(
            "/v1/detect",
            json={"image": "http://169.254.169.254/latest/meta-data/", "prompt": "wallet"},
        )
        assert resp_bad.status_code == 400

        # 2. Truyền base64 hợp lệ nhưng model lỗi giữa chừng -> temp file PHẢI bị xóa trong finally
        data_uri = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff\xe0data").decode(
            "ascii"
        )
        resp_err = client.post(
            "/v1/detect",
            json={"image": data_uri, "prompt": "wallet"},
        )
        assert resp_err.status_code == 500
        assert len(seen_temp_paths) == 1
        assert not os.path.exists(seen_temp_paths[0])
    finally:
        mod.app.state.inferencer = None
