FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Upgrade pip and install CPU-only PyTorch wheels (+cpu guarantees CPU wheel while keeping PyPI for deps)
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir \
    torch==2.5.1+cpu torchvision==0.20.1+cpu \
    --extra-index-url https://download.pytorch.org/whl/cpu

RUN pip install --no-cache-dir \
    "numpy>=1.26,<2" \
    "pillow>=10.0.0" \
    "opencv-python-headless>=4.9.0" \
    "fastapi>=0.109.2" \
    "uvicorn>=0.27.1" \
    "pydantic>=2.6.0" \
    "pyyaml>=6.0" \
    "einops>=0.7.0" \
    "requests>=2.31.0" \
    "gdown>=5.0.0" \
    "rapidocr-onnxruntime>=1.3.24" && \
    pip install --no-cache-dir --no-deps "vietocr==0.3.13"

COPY server.py /app/server.py
COPY weights/vgg_seq2seq.yml /app/weights/vgg_seq2seq.yml

RUN mkdir -p /app/weights /app/cache/torch /app/cache/tmp /app/cache/xdg

ENV TORCH_HOME=/app/cache/torch
ENV XDG_CACHE_HOME=/app/cache/xdg
ENV TMPDIR=/app/cache/tmp
ENV OCR_VIETOCR_WEIGHTS=vgg_seq2seq
ENV OCR_VIETOCR_WEIGHTS_DIR=/app/weights
ENV OCR_DEVICE=cpu

EXPOSE 8002

HEALTHCHECK --interval=30s --timeout=10s --start-period=180s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8002/health || exit 1

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8002"]
