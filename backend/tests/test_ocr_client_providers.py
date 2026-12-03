import base64
import io
import json
import urllib.error
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.ai.ocr.card_parser import OCRLine
from app.ai.ocr.ocr_engine import CardOCREngine
from app.core.config import settings


def _make_jpeg_bytes(width: int = 800, height: int = 500) -> bytes:
    img = Image.new("RGB", (width, height), color=(235, 235, 235))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def test_config_exposes_ocr_microservice_settings():
    assert settings.OCR_PROVIDER in {"remote", "local", "hybrid"}
    assert settings.OCR_SERVICE_URL.startswith("http")
    assert settings.OCR_TIMEOUT_SECONDS > 0


def test_remote_provider_extract_lines_and_parses_card():
    engine = CardOCREngine(
        provider="remote",
        ocr_service_url="http://127.0.0.1:8002",
        timeout_seconds=10.0,
    )

    remote_payload = {
        "status": "success",
        "vietocr_used": True,
        "elapsed_ms": 312.5,
        "lines": [
            {
                "text": "CĂN CƯỚC CÔNG DÂN",
                "confidence": 0.94,
                "bbox": [[50.0, 20.0], [500.0, 20.0], [500.0, 55.0], [50.0, 55.0]],
            },
            {
                "text": "079203012345",
                "confidence": 0.98,
                "bbox": [[50.0, 80.0], [420.0, 80.0], [420.0, 115.0], [50.0, 115.0]],
            },
            {
                "text": "NGUYỄN VĂN AN",
                "confidence": 0.95,
                "bbox": [[50.0, 140.0], [400.0, 140.0], [400.0, 175.0], [50.0, 175.0]],
            },
        ],
    }

    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_ctx = MagicMock()
        mock_ctx.read.return_value = json.dumps(remote_payload).encode("utf-8")
        mock_urlopen.return_value.__enter__.return_value = mock_ctx

        parsed = engine.extract_card(_make_jpeg_bytes())

    req_arg = mock_urlopen.call_args.args[0]
    assert req_arg.full_url == "http://127.0.0.1:8002/v1/ocr/lines"
    sent_body = json.loads(req_arg.data.decode("utf-8"))
    assert "image_base64" in sent_body
    assert sent_body["apply_clahe"] is True

    assert parsed.card_type == "cccd"
    assert parsed.holder_name == "NGUYỄN VĂN AN"
    assert parsed.card_number_masked == "0792****2345"
    assert parsed.card_number_last4 == "2345"
    assert "079203012345" not in parsed.raw_ocr_text


def test_remote_provider_raises_when_service_unreachable():
    engine = CardOCREngine(
        provider="remote",
        ocr_service_url="http://127.0.0.1:8002",
        timeout_seconds=5.0,
    )

    with (
        patch("urllib.request.urlopen", side_effect=urllib.error.URLError("Connection refused")),
        patch.object(engine, "_extract_lines_local") as mock_local,
        pytest.raises(RuntimeError, match="OCR service"),
    ):
        engine.extract_lines(_make_jpeg_bytes())

    mock_local.assert_not_called()


def test_hybrid_provider_prefers_remote_when_available():
    engine = CardOCREngine(
        provider="hybrid",
        ocr_service_url="http://127.0.0.1:8002",
    )
    expected_lines = [
        OCRLine(text="THẺ SINH VIÊN", confidence=0.95, bbox=[[0, 0], [100, 0], [100, 30], [0, 30]])
    ]

    with (
        patch.object(engine, "_extract_lines_remote", return_value=expected_lines) as mock_remote,
        patch.object(engine, "_extract_lines_local") as mock_local,
    ):
        lines = engine.extract_lines(_make_jpeg_bytes())

    assert lines == expected_lines
    mock_remote.assert_called_once()
    mock_local.assert_not_called()


def test_hybrid_provider_falls_back_to_local_when_remote_fails():
    engine = CardOCREngine(
        provider="hybrid",
        ocr_service_url="http://127.0.0.1:8002",
    )
    fallback_lines = [
        OCRLine(text="2412920025", confidence=0.91, bbox=[[0, 0], [100, 0], [100, 30], [0, 30]])
    ]

    with (
        patch.object(
            engine,
            "_extract_lines_remote",
            side_effect=RuntimeError("OCR service offline"),
        ) as mock_remote,
        patch.object(engine, "_extract_lines_local", return_value=fallback_lines) as mock_local,
    ):
        lines = engine.extract_lines(_make_jpeg_bytes())

    assert lines == fallback_lines
    mock_remote.assert_called_once()
    mock_local.assert_called_once()


def test_local_provider_never_calls_remote():
    engine = CardOCREngine(provider="local")
    local_lines = [
        OCRLine(text="LOCAL LINE", confidence=0.9, bbox=[[0, 0], [100, 0], [100, 30], [0, 30]])
    ]

    with (
        patch.object(engine, "_extract_lines_remote") as mock_remote,
        patch.object(engine, "_extract_lines_local", return_value=local_lines) as mock_local,
    ):
        lines = engine.extract_lines(_make_jpeg_bytes())

    assert lines == local_lines
    mock_remote.assert_not_called()
    mock_local.assert_called_once()


def test_ocr_microservice_endpoints_with_mocked_models():
    from ocr_service import server as ocr_server

    class FakeRapidOCR:
        def __call__(self, img):
            return (
                [
                    [[[50, 20], [500, 20], [500, 55], [50, 55]], "CAN CUOC CONG DAN", 0.92],
                    [[[50, 80], [420, 80], [420, 115], [50, 115]], "079203012345", 0.97],
                    [[[50, 140], [400, 140], [400, 175], [50, 175]], "NGUYEN VAN AN", 0.90],
                ],
                None,
            )

    class FakeVietOCR:
        def __init__(self):
            self._outputs = iter(["CĂN CƯỚC CÔNG DÂN", "079203012345", "NGUYỄN VĂN AN"])

        def predict(self, pil_img, return_prob: bool = False):
            val = next(self._outputs)
            return (val, 0.95) if return_prob else val

    ocr_server.app.state.rapid_ocr = FakeRapidOCR()
    ocr_server.app.state.viet_ocr = FakeVietOCR()
    ocr_server.app.state.device = "cpu"
    ocr_server.app.state.vietocr_weights = "vgg_seq2seq"

    client = TestClient(ocr_server.app)

    health_resp = client.get("/health")
    assert health_resp.status_code == 200
    health_body = health_resp.json()
    assert health_body["status"] == "ok"
    assert health_body["rapidocr_loaded"] is True
    assert health_body["vietocr_loaded"] is True

    img_b64 = base64.b64encode(_make_jpeg_bytes()).decode("ascii")
    ocr_resp = client.post(
        "/v1/ocr/lines",
        json={"image_base64": img_b64, "apply_clahe": True},
    )
    assert ocr_resp.status_code == 200
    body = ocr_resp.json()
    assert body["status"] == "success"
    assert body["vietocr_used"] is True
    assert [ln["text"] for ln in body["lines"]] == [
        "CĂN CƯỚC CÔNG DÂN",
        "079203012345",
        "NGUYỄN VĂN AN",
    ]

    bad_resp = client.post("/v1/ocr/lines", json={"image_base64": "!!!not-base64!!!"})
    assert bad_resp.status_code == 400
