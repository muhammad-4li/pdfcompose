# syntax=docker/dockerfile:1
FROM python:3.11-slim

WORKDIR /srv

# libglib2.0-0 provides libgthread-2.0.so.0/libglib-2.0.so.0, required by cv2
# (a transitive dependency of `supervision`, itself a dependency of `rfdetr`) —
# without it, `import cv2` fails with "libgthread-2.0.so.0: cannot open shared
# object file" on this slim base image. Confirmed via `ldd` on cv2's compiled
# extension.
#
# fonts-croscore bundles Arimo/Tinos/Cousine (Regular/Bold/Italic/BoldItalic)
# at /usr/share/fonts/truetype/croscore/, and fonts-crosextra-carlito bundles
# Carlito at /usr/share/fonts/truetype/crosextra/ — the 4-family, user-
# selectable font whitelist app/fonts.py's FONT_REGISTRY registers per compose
# page. These are metric-compatible substitutes for Arial/Times New Roman/
# Courier New/Calibri respectively (Apache-2.0/OFL licensed), chosen over
# DejaVu Sans because DejaVu measures +13.62% wider than those common document
# fonts at the same nominal size — these 4 substitutes both keep DejaVu's
# Unicode coverage (Latin Extended, Cyrillic, Greek — the WGL4 charset) AND
# preserve metric parity with the fonts documents are usually designed around.
# PyMuPDF's own base-14 fonts are WinAnsi/Latin-1 only; confirmed via live
# testing that accented Latin outside Latin-1, Cyrillic, and CJK all render
# as '?' with them.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libgl1 libglib2.0-0 fonts-croscore fonts-crosextra-carlito \
    && rm -rf /var/lib/apt/lists/*

# Fast/small deps in their own layer, cached separately from the heavy ML
# layer below — a change to requirements-ml.txt won't force these to redownload.
COPY requirements-core.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout=100 --retries=10 -r requirements-core.txt

# Plain `pip install torch` on Linux defaults to the CUDA-enabled build, which
# on recent torch releases pulls in nvidia_cudnn/nvidia_cublas/nvidia_nccl/
# triton/cuda_toolkit etc as separate multi-hundred-MB packages — totally
# unneeded here (this service runs CPU-only, no GPU exists in this container
# regardless of the host). Installing the CPU-only build from PyTorch's
# own dedicated index FIRST means rfdetr's later `torch>=2.2.0` requirement is
# already satisfied and pip won't pull the CUDA variant on top of it.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout=100 --retries=10 \
    --index-url https://download.pytorch.org/whl/cpu \
    torch==2.13.0 torchvision==0.28.0

# Remaining heavy ML deps (transformers etc, pulled in via rfdetr) — the layer
# most likely to hit a slow-connection read timeout even with CUDA excluded.
# The cache mount is what actually matters for retries: `--mount=type=cache`
# persists pip's downloaded wheels across separate `docker build` invocations
# (it's not part of the final image, so it doesn't bloat image size), so a
# retried build after a mid-download timeout resumes from already-cached
# wheels instead of re-downloading from zero. Requires BuildKit (default in
# modern Docker Desktop/`docker compose build`) and the `# syntax=` line above.
COPY requirements-ml.txt .
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout=100 --retries=10 -r requirements-ml.txt

COPY app ./app

# Bake FFDetr model weights into the image so containers never depend on network
# access at runtime/cold start. Best-effort (|| true): if this fails (e.g. no
# network/disk space at build time), get_model() in main.py falls back to a
# lazy download on first /detect call instead of failing the whole build —
# /rasterize (PyMuPDF, fully independent of this) must never be blocked by it.
RUN python -c "from app.detector import load_model; load_model()" || true

ENV OMP_NUM_THREADS=2 \
    PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
