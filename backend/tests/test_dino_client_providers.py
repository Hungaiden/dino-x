from unittest.mock import MagicMock, patch

import pytest

from app.ai.detection.dino_client import DinoClient, DinoDetectionResult


def test_default_provider_is_grounding_dino():
    client = DinoClient()
    assert client.provider == "grounding_dino"


def test_grounding_dino_provider_returns_standardized_results():
    client = DinoClient(
        provider="grounding_dino",
        gdino_service_url="http://127.0.0.1:8001",
        bbox_threshold=0.25,
    )

    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_ctx = MagicMock()
        mock_ctx.read.return_value = (
            b'{"status": "success", "objects": ['
            b'{"category": "airpods", "score": 0.4702, "bbox": [237.13, 300.51, 742.98, 670.87]},'
            b'{"category": "noise", "score": 0.12, "bbox": [10.0, 10.0, 50.0, 50.0]}'
            b"]}"
        )
        mock_urlopen.return_value.__enter__.return_value = mock_ctx

        results = client.detect_objects(
            image_url_or_base64="http://localhost:9005/lost-and-found/sample.jpg",
            prompt_text="headphones.earphones.airpods",
        )

    assert len(results) == 1
    assert isinstance(results[0], DinoDetectionResult)
    assert results[0].category == "airpods"
    assert results[0].score == pytest.approx(0.4702)
    assert results[0].bbox == [237.13, 300.51, 742.98, 670.87]


def test_hybrid_provider_uses_grounding_dino_when_available():
    client = DinoClient(
        provider="hybrid",
        gdino_service_url="http://127.0.0.1:8001",
        token="dummy-dinox-token",
        bbox_threshold=0.25,
    )

    with (
        patch.object(
            client,
            "_detect_via_grounding_dino",
            return_value=[DinoDetectionResult("wallet", 0.55, [10.0, 20.0, 100.0, 200.0])],
        ) as mock_gdino,
        patch.object(client, "_detect_via_dinox") as mock_dinox,
    ):
        results = client.detect_objects("http://localhost/img.jpg", "wallet.purse")

    assert len(results) == 1
    assert results[0].category == "wallet"
    mock_gdino.assert_called_once()
    mock_dinox.assert_not_called()


def test_hybrid_provider_falls_back_to_dinox_when_grounding_dino_unreachable():
    client = DinoClient(
        provider="hybrid",
        gdino_service_url="http://127.0.0.1:8001",
        token="dummy-dinox-token",
        bbox_threshold=0.25,
    )

    with (
        patch.object(
            client,
            "_detect_via_grounding_dino",
            side_effect=RuntimeError("Grounding DINO service offline"),
        ) as mock_gdino,
        patch.object(
            client,
            "_detect_via_dinox",
            return_value=[DinoDetectionResult("keys", 0.61, [5.0, 5.0, 80.0, 80.0])],
        ) as mock_dinox,
    ):
        results = client.detect_objects("http://localhost/img.jpg", "keys")

    assert len(results) == 1
    assert results[0].category == "keys"
    mock_gdino.assert_called_once()
    mock_dinox.assert_called_once()
