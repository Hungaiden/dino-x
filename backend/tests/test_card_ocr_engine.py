import io

import numpy as np
from PIL import Image

from app.ai.ocr.card_parser import OCRLine
from app.ai.ocr.ocr_engine import (
    CardOCREngine,
    build_vietocr_config,
    crop_text_polygon,
    merge_rapid_and_vietocr_text,
    preprocess_card_image,
    sort_ocr_lines_reading_order,
)


def _make_test_image_bytes(width: int, height: int) -> bytes:
    img = Image.new("RGB", (width, height), color=(220, 230, 240))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def test_preprocess_card_image_rotates_portrait_card_and_upscales_small_crop():
    # Ảnh thẻ bị chụp dựng dọc (300x500) phải tự động xoay ngang và nâng độ phân giải
    portrait_bytes = _make_test_image_bytes(width=300, height=500)
    processed = preprocess_card_image(portrait_bytes, apply_clahe=True)
    h, w = processed.shape[:2]
    assert w > h
    assert w >= 800


def test_crop_text_polygon_returns_valid_pil_image():
    img = np.full((300, 600, 3), 255, dtype=np.uint8)
    polygon = [[50.0, 40.0], [350.0, 42.0], [350.0, 82.0], [50.0, 80.0]]
    cropped = crop_text_polygon(img, polygon)
    assert isinstance(cropped, Image.Image)
    assert cropped.width >= 280
    assert cropped.height >= 35


def test_sort_ocr_lines_reading_order_top_to_bottom_then_left_to_right():
    lines = [
        OCRLine(
            text="NGUYỄN VĂN AN",
            confidence=0.95,
            bbox=[[100, 120], [300, 120], [300, 150], [100, 150]],
        ),
        OCRLine(
            text="079203012345",
            confidence=0.97,
            bbox=[[260, 60], [450, 60], [450, 90], [260, 90]],
        ),
        OCRLine(
            text="Số / No.:",
            confidence=0.92,
            bbox=[[100, 62], [240, 62], [240, 92], [100, 92]],
        ),
    ]
    sorted_lines = sort_ocr_lines_reading_order(lines)
    assert [ln.text for ln in sorted_lines] == ["Số / No.:", "079203012345", "NGUYỄN VĂN AN"]


def test_merge_rapid_and_vietocr_text_prefers_rapid_for_digits_and_vietocr_for_vn_text():
    # Dòng thuần số thẻ ngân hàng -> ưu tiên PP-OCRv4 (RapidOCR) để tránh VietOCR đoán nhầm dấu
    text_num, conf_num = merge_rapid_and_vietocr_text(
        rapid_text="9704 3668 1234 5678",
        rapid_conf=0.96,
        viet_text="9704 3668 1234 567B",
        viet_conf=0.81,
    )
    assert text_num == "9704 3668 1234 5678"
    assert conf_num == 0.96

    # Dòng họ tên tiếng Việt có dấu -> ưu tiên VietOCR
    text_vn, conf_vn = merge_rapid_and_vietocr_text(
        rapid_text="NGUYEN VAN ANH",
        rapid_conf=0.91,
        viet_text="NGUYỄN VĂN ÁNH",
        viet_conf=0.94,
    )
    assert text_vn == "NGUYỄN VĂN ÁNH"
    assert conf_vn >= 0.91


def test_merge_rapid_and_vietocr_preserves_embedded_cccd_and_mssv_from_rapid():
    # Lỗi thực tế bài LÊ VĂN LONG: RapidOCR đọc đúng 'IDumber.031198009876' (0.94), VietOCR đọc nhầm thành '001198009876' (0.82)
    text_id, _ = merge_rapid_and_vietocr_text(
        rapid_text="IDumber.031198009876",
        rapid_conf=0.94,
        viet_text="ID number:001198009876",
        viet_conf=0.82,
    )
    assert "031198009876" in text_id
    assert "001198009876" not in text_id

    # Lỗi thực tế bài TRẦN MINH HIẾU: RapidOCR đọc đúng 'BI5DCAT072' (0.97), VietOCR biến số 5, 0 thành S, O ('BISDCATO72')
    text_mssv, _ = merge_rapid_and_vietocr_text(
        rapid_text="BI5DCAT072",
        rapid_conf=0.97,
        viet_text="BISDCATO72",
        viet_conf=0.86,
    )
    assert text_mssv == "BI5DCAT072"

    # Mã SV chuẩn PTIT: RapidOCR conf 0.99 > VietOCR conf 0.75
    text_ptit, _ = merge_rapid_and_vietocr_text(
        rapid_text="B23DCAT201",
        rapid_conf=0.99,
        viet_text="B23DCAT201",
        viet_conf=0.75,
    )
    assert text_ptit == "B23DCAT201"


def test_card_ocr_engine_extract_card_with_mocked_models():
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

    engine = CardOCREngine(rapid_ocr=FakeRapidOCR(), viet_ocr=FakeVietOCR(), use_vietocr=True)
    img_bytes = _make_test_image_bytes(800, 500)
    parsed = engine.extract_card(img_bytes)

    assert parsed.card_type == "cccd"
    assert parsed.holder_name == "NGUYỄN VĂN AN"
    assert parsed.card_number_masked == "0792****2345"
    assert parsed.card_number_last4 == "2345"
    assert "079203012345" not in parsed.raw_ocr_text


def test_build_vietocr_config_loads_offline_without_network(tmp_path, monkeypatch):
    import sys
    import types

    cfg_file = tmp_path / "vgg_seq2seq.yml"
    cfg_file.write_text(
        "vocab: abc\ncnn:\n  pretrained: true\npredictor:\n  beamsearch: true\nweights: https://vocr.vn/bad.pth\n",
        encoding="utf-8",
    )
    pth_file = tmp_path / "vgg_seq2seq.pth"
    pth_file.write_bytes(b"fake-weights")

    class FakeCfg:
        @staticmethod
        def load_config_from_file(path: str):
            assert path == str(cfg_file)
            return {
                "vocab": "abc",
                "cnn": {"pretrained": True},
                "predictor": {"beamsearch": True},
                "weights": "https://vocr.vn/bad.pth",
            }

        @staticmethod
        def load_config_from_name(_name: str):
            raise AssertionError(
                "Should not call remote Cfg.load_config_from_name when local .yml exists"
            )

    vietocr_mod = types.ModuleType("vietocr")
    vietocr_tool_mod = types.ModuleType("vietocr.tool")
    vietocr_config_mod = types.ModuleType("vietocr.tool.config")
    vietocr_config_mod.Cfg = FakeCfg
    vietocr_tool_mod.config = vietocr_config_mod
    vietocr_mod.tool = vietocr_tool_mod

    monkeypatch.setitem(sys.modules, "vietocr", vietocr_mod)
    monkeypatch.setitem(sys.modules, "vietocr.tool", vietocr_tool_mod)
    monkeypatch.setitem(sys.modules, "vietocr.tool.config", vietocr_config_mod)

    cfg = build_vietocr_config("vgg_seq2seq", "cpu", weights_dir=tmp_path)
    assert cfg["weights"] == str(pth_file)
    assert cfg["cnn"]["pretrained"] is False
    assert cfg["device"] == "cpu"
    assert cfg["predictor"]["beamsearch"] is False


def test_upright_vertical_card_keeps_0_deg_and_reads_top_to_bottom():
    # Thẻ dọc tự nhiên (chữ viết ngang sẵn trên khổ 360x600):
    # RapidOCR phát hiện các box nằm ngang ngay ở góc 0° -> KHÔNG được xoay 90° CW!
    class FakeRapidUprightVertical:
        def __init__(self):
            self.seen_shapes: list[tuple[int, int]] = []

        def __call__(self, img):
            h, w = img.shape[:2]
            self.seen_shapes.append((h, w))
            # Nếu vẫn giữ nguyên khổ dọc (h > w), các dòng chữ nằm ngang rõ nét từ trên xuống
            if h > w:
                return (
                    [
                        [
                            [[40, 40], [680, 40], [680, 80], [40, 80]],
                            "TRUONG DAI HOC VAN LANG",
                            0.94,
                        ],
                        [[[120, 120], [560, 120], [560, 160], [120, 160]], "THE SINH VIEN", 0.92],
                        [
                            [[80, 260], [640, 260], [640, 300], [80, 300]],
                            "NGUYEN TRINH QUYNH NHI",
                            0.93,
                        ],
                        [
                            [[100, 420], [520, 420], [520, 460], [100, 460]],
                            "MSSV: 187DH10695",
                            0.96,
                        ],
                    ],
                    None,
                )
            # Nếu bị ép xoay ngang (w > h), chữ trở thành dựng dọc
            return (
                [
                    [[[40, 100], [80, 100], [80, 460], [40, 460]], "MSSV: 187DH10695", 0.91],
                    [
                        [[360, 80], [400, 80], [400, 520], [360, 520]],
                        "TRUONG DAI HOC VAN LANG",
                        0.89,
                    ],
                ],
                None,
            )

    rapid = FakeRapidUprightVertical()
    engine = CardOCREngine(rapid_ocr=rapid, use_vietocr=False)
    portrait_bytes = _make_test_image_bytes(width=360, height=600)
    parsed = engine.extract_card(portrait_bytes, post_title="Nhặt được thẻ sinh viên")

    assert parsed.extracted_metadata.get("rotation_deg") == 0
    assert parsed.issuer_org == "Trường Đại học Văn Lang"
    assert parsed.raw_ocr_text.splitlines()[0] == "TRUONG DAI HOC VAN LANG"
    assert parsed.raw_ocr_text.splitlines()[-1] == "MSSV: 187DH10695"


def test_sideways_horizontal_card_rotates_90_cw_automatically():
    # Thẻ ngang bị chụp nghiêng dựng dọc (khổ 360x600 nhưng chữ ở góc 0° bị dựng đứng):
    # Khi thấy đa số box ở góc 0° bị dựng dọc -> tự xoay 90° CW về ngang để đọc chuẩn
    class FakeRapidSidewaysCard:
        def __call__(self, img):
            h, w = img.shape[:2]
            if h > w:
                # Ở góc 0°, các khung chữ dựng đứng (box_h > box_w)
                return (
                    [
                        [[[60, 80], [100, 80], [100, 420], [60, 420]], "CAN CUOC", 0.72],
                        [[[160, 100], [200, 100], [200, 460], [160, 460]], "079203012345", 0.75],
                    ],
                    None,
                )
            # Sau khi xoay 90° CW (w > h), chữ nằm ngang rõ nét
            return (
                [
                    [[[50, 30], [500, 30], [500, 70], [50, 70]], "CAN CUOC CONG DAN", 0.95],
                    [[[50, 100], [460, 100], [460, 140], [50, 140]], "079203012345", 0.98],
                    [[[50, 170], [440, 170], [440, 210], [50, 210]], "NGUYEN VAN AN", 0.94],
                ],
                None,
            )

    engine = CardOCREngine(rapid_ocr=FakeRapidSidewaysCard(), use_vietocr=False)
    portrait_bytes = _make_test_image_bytes(width=360, height=600)
    parsed = engine.extract_card(portrait_bytes, post_title="Nhặt được CCCD")

    assert parsed.extracted_metadata.get("rotation_deg") == 90
    assert parsed.card_type == "cccd"
    assert parsed.card_number_last4 == "2345"
