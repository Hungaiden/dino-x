FROM python:3.10-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    curl \
    libgl1 \
    libglib2.0-0 \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir "numpy==1.26.4" "setuptools==68.2.2" "wheel"

RUN pip install --no-cache-dir \
    torch==2.1.2+cpu torchvision==0.16.2+cpu torchaudio==2.1.2+cpu \
    --extra-index-url https://download.pytorch.org/whl/cpu

RUN pip install --no-cache-dir "mmengine==0.10.5" "mmcv==2.1.0" \
    -f https://download.openmmlab.com/mmcv/dist/cpu/torch2.1/index.html

RUN pip install --no-cache-dir "fastapi>=0.109.2" "uvicorn>=0.27.1" "transformers==4.38.2" "nltk==3.8.1" \
    "fairscale" "pycocotools" "shapely" "timm" "einops" "scipy" "terminaltables" "pillow" "matplotlib" \
    "opencv-python==4.9.0.80" "numpy==1.26.4" && \
    python -m nltk.downloader -q punkt averaged_perceptron_tagger

RUN git clone -b v3.3.0 https://github.com/open-mmlab/mmdetection.git /app/mmdetection && \
    pip install --no-cache-dir --no-build-isolation -e /app/mmdetection && \
    pip install --no-cache-dir "numpy==1.26.4" "opencv-python==4.9.0.80"

COPY server.py /app/server.py
RUN mkdir -p /app/weights

ENV MPLBACKEND=Agg
ENV MMDET_DIR=/app/mmdetection

EXPOSE 8001

HEALTHCHECK --interval=30s --timeout=10s --start-period=180s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8001/health || exit 1

CMD ["uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8001"]
