#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
VENV_DIR="${BACKEND_DIR}/.venv-gdino"
MMDET_DIR="${SCRIPT_DIR}/mmdetection"
WEIGHTS_DIR="${SCRIPT_DIR}/weights"
CKPT_FILE="${WEIGHTS_DIR}/groundingdino_swint_ogc_mmdet-822d7e9d.pth"
CKPT_URL="https://download.openmmlab.com/mmdetection/v3.0/grounding_dino/groundingdino_swint_ogc_mmdet-822d7e9d.pth"

if [ ! -d "${VENV_DIR}" ]; then
    echo "=== [1/6] Tạo môi trường Python 3.10 độc lập tại ${VENV_DIR} ==="
    uv venv "${VENV_DIR}" --python 3.10 --seed
else
    echo "=== [1/6] Đã có sẵn môi trường ${VENV_DIR} (Giữ nguyên không tạo lại) ==="
fi

PIP_BIN="${VENV_DIR}/bin/pip"
PY_BIN="${VENV_DIR}/bin/python"

if [ ! -d "${VENV_DIR}/lib/python3.10/site-packages/mmcv" ]; then
    echo "=== [2/6] Cài đặt NumPy 1.26.4 & Setuptools ==="
    "${PIP_BIN}" install "numpy==1.26.4" "setuptools==68.2.2" "wheel"

    echo "=== [3/6] Cài đặt PyTorch 2.1.2 (CPU) & MMCV 2.1.0 + MMEngine 0.10.5 ==="
    "${PIP_BIN}" install torch==2.1.2 torchvision==0.16.2 torchaudio==2.1.2 --index-url https://download.pytorch.org/whl/cpu
    "${PIP_BIN}" install "mmengine==0.10.5" "mmcv==2.1.0" -f https://download.openmmlab.com/mmcv/dist/cpu/torch2.1/index.html
else
    echo "=== [2-3/6] PyTorch 2.1.2 & MMCV 2.1.0 đã cài xong! Bỏ qua bước biên dịch C++ ==="
fi

if [ ! -d "${VENV_DIR}/lib/python3.10/site-packages/transformers" ]; then
    echo "=== [4/6] Cài đặt FastAPI, Transformers, NLTK & các thư viện phụ trợ ==="
    "${PIP_BIN}" install "fastapi>=0.109.2" "uvicorn>=0.27.1" "transformers==4.38.2" "nltk==3.8.1" \
        "fairscale" "pycocotools" "shapely" "timm" "einops" "scipy" "terminaltables" "pillow" "matplotlib" "opencv-python==4.9.0.80" "numpy==1.26.4"
else
    echo "=== [4/6] FastAPI, Transformers & các thư viện phụ trợ đã cài xong! ==="
fi

"${PY_BIN}" -m nltk.downloader -q punkt averaged_perceptron_tagger

echo "=== [5/6] Clone và cài đặt MMDetection v3.3.0 ==="
if [ ! -d "${MMDET_DIR}" ]; then
    git clone -b v3.3.0 https://github.com/open-mmlab/mmdetection.git "${MMDET_DIR}"
fi
"${PIP_BIN}" install --no-build-isolation -e "${MMDET_DIR}"
"${PIP_BIN}" install "numpy==1.26.4" "opencv-python==4.9.0.80"

echo "=== [6/6] Kiểm tra / Tải trọng số Grounding DINO Swin-T ==="
mkdir -p "${WEIGHTS_DIR}"
if [ ! -f "${CKPT_FILE}" ]; then
    echo "Đang tải checkpoint Pre-trained Swin-T (~690 MB) về ${CKPT_FILE}..."
    curl -L "${CKPT_URL}" -o "${CKPT_FILE}"
fi

"${PY_BIN}" -c "import torch, mmcv, mmdet; print('✅ Cài đặt hoàn tất! PyTorch:', torch.__version__, '| MMCV:', mmcv.__version__, '| MMDet:', mmdet.__version__)"
echo "💡 Mẹo: Nếu bạn đã Fine-tune trên Colab, hãy chép file 'grounding_dino_finetune_colab.py' và 'best_coco_*.pth' vào thư mục: ${WEIGHTS_DIR}/"
