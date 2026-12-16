from unittest.mock import MagicMock, patch

import pytest

from app.ai.detection.dino_client import DinoClient, DinoDetectionResult


@pytest.mark.parametrize("provider", ["hybrid", "dinox"])
@pytest.mark.parametrize("offline", [True, False])
def test_card_local_only_never_calls_cloud(provider, offline):
    client = DinoClient(provider=provider, token="test-token")
    with (
        patch.object(client, "_detect_via_grounding_dino", return_value=[]) as local,
        patch.object(client, "_detect_via_dinox", return_value=[]) as cloud,
    ):
        if offline:
            local.side_effect = TimeoutError()
            with pytest.raises(TimeoutError):
                client.detect_objects("card", "id card", local_only=True)
        else:
            assert client.detect_objects("card", "id card", local_only=True) == []
        local.assert_called_once()
        cloud.assert_not_called()
        client.detect_objects("item", "bag")
        cloud.assert_called_once()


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


def test_grounding_dino_deduplicates_overlapping_and_nested_card_boxes():
    client = DinoClient(
        provider="grounding_dino",
        gdino_service_url="http://127.0.0.1:8001",
        bbox_threshold=0.25,
    )

    payload = (
        b'{"status": "success", "objects": ['
        b'{"category": "driver license", "score": 0.78, "bbox": [10.0, 10.0, 590.0, 390.0]},'
        b'{"category": "id card", "score": 0.69, "bbox": [12.0, 14.0, 586.0, 388.0]},'
        b'{"category": "document", "score": 0.54, "bbox": [8.0, 12.0, 592.0, 392.0]},'
        b'{"category": "card", "score": 0.81, "bbox": [25.0, 18.0, 150.0, 90.0]}'
        b"]}"
    )

    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_ctx = MagicMock()
        mock_ctx.read.return_value = payload
        mock_urlopen.return_value.__enter__.return_value = mock_ctx

        results = client.detect_objects(
            image_url_or_base64="http://localhost:9005/lost-and-found/gplx.jpg",
            prompt_text="id card.citizen identity card.card.student card.driver license.passport.document",
        )

    assert len(results) == 1
    assert results[0].category == "driver license"
    assert results[0].score == pytest.approx(0.78)


def test_grounding_dino_keeps_distinct_side_by_side_cards_and_high_contrast_inner_object():
    client = DinoClient(
        provider="grounding_dino",
        gdino_service_url="http://127.0.0.1:8001",
        bbox_threshold=0.25,
    )

    # Hai thẻ đặt cạnh nhau không giao nhau -> giữ nguyên cả 2
    payload = (
        b'{"status": "success", "objects": ['
        b'{"category": "driver license", "score": 0.80, "bbox": [10.0, 20.0, 290.0, 200.0]},'
        b'{"category": "id card", "score": 0.74, "bbox": [310.0, 20.0, 590.0, 200.0]}'
        b"]}"
    )

    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_ctx = MagicMock()
        mock_ctx.read.return_value = payload
        mock_urlopen.return_value.__enter__.return_value = mock_ctx

        results = client.detect_objects(
            image_url_or_base64="http://localhost:9005/lost-and-found/two_cards.jpg",
            prompt_text="id card.driver license.card",
        )

    assert len(results) == 2
    assert {r.category for r in results} == {"driver license", "id card"}

    # Box nền khổng lồ điểm thấp (0.28) KHÔNG được nuốt mất vật thể rõ nét bên trong (0.85)
    bg_payload = (
        b'{"status": "success", "objects": ['
        b'{"category": "document", "score": 0.28, "bbox": [0.0, 0.0, 1000.0, 1000.0]},'
        b'{"category": "wallet", "score": 0.85, "bbox": [250.0, 250.0, 550.0, 500.0]}'
        b"]}"
    )
    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_ctx = MagicMock()
        mock_ctx.read.return_value = bg_payload
        mock_urlopen.return_value.__enter__.return_value = mock_ctx

        bg_results = client.detect_objects(
            image_url_or_base64="http://localhost:9005/lost-and-found/desk_wallet.jpg",
            prompt_text="wallet.document",
        )

    assert len(bg_results) == 2
    assert any(r.category == "wallet" and r.score == pytest.approx(0.85) for r in bg_results)
