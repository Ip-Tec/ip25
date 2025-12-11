# ===========================
# Base Image
# ===========================
FROM python:3.10-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    FORCE_CPU=1 \
    CUDA_VISIBLE_DEVICES=""

# ===========================
# System Dependencies
# ===========================
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl git build-essential ffmpeg libsndfile1 libsndfile1-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# ===========================
# Install PyTorch (CPU only)
# Cached separately so it never re-downloads unless you change this line.
# ===========================
RUN pip install --upgrade pip && \
    pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu

# ===========================
# Python Dependencies
# ===========================
COPY backend/requirements.txt .

# Prevent CUDA-related packages from installing
ENV TORCH_CUDA_ARCH_LIST=""

RUN pip install -r requirements.txt

# ===========================
# Copy Project
# ===========================
COPY backend/ .

# ===========================
# Extra Directories
# ===========================
RUN mkdir -p models_cache feedback_data

# ===========================
# Network config
# ===========================
EXPOSE 8000

# ===========================
# Health Check
# ===========================
HEALTHCHECK --interval=30s --timeout=30s --start-period=7s \
    CMD curl -f http://localhost:8000/ || exit 1

# ===========================
# Start server
# ===========================
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
