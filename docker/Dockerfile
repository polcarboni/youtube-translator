FROM nvcr.io/nvidia/l4t-jetpack:r36.4.0

ENV DEBIAN_FRONTEND=noninteractive

# System packages (cmake comes from pip below, apt's 3.22 is too old)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential git ninja-build pkg-config \
    python3 python3-dev python3-pip python3-venv \
    libopenblas-dev ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# CMake >= 3.24 required by CTranslate2 (capped below 4.x for submodule compatibility)
RUN python3 -m pip install --no-cache-dir "cmake>=3.27,<4" \
 && cmake --version

ENV PATH=/usr/local/cuda/bin:$PATH
ENV LD_LIBRARY_PATH=/usr/local/cuda/lib64:/usr/local/lib:$LD_LIBRARY_PATH

# --- Build CTranslate2 (Orin = compute capability 8.7) ---
WORKDIR /opt
RUN git clone --recursive https://github.com/OpenNMT/CTranslate2.git

WORKDIR /opt/CTranslate2/build
RUN cmake .. -GNinja \
      -DCMAKE_BUILD_TYPE=Release \
      -DWITH_CUDA=ON -DWITH_CUDNN=ON \
      -DCMAKE_CUDA_ARCHITECTURES=87 \
      -DWITH_MKL=OFF -DWITH_OPENBLAS=ON -DWITH_RUY=ON \
      -DOPENMP_RUNTIME=COMP

RUN ninja -j2
RUN ninja install && ldconfig

# --- Python 3.11 (yt-dlp >= 2026.11 needs it; Ubuntu 22.04 only ships 3.10) ---
# Placed after the CTranslate2 build so its long compile stays cached.
RUN apt-get update && apt-get install -y --no-install-recommends software-properties-common gpg-agent \
 && add-apt-repository -y ppa:deadsnakes/ppa \
 && apt-get update && apt-get install -y --no-install-recommends python3.11 python3.11-dev python3.11-venv \
 && rm -rf /var/lib/apt/lists/*

# --- Python environment and bindings ---
RUN python3.11 -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

WORKDIR /opt/CTranslate2/python
RUN pip install --no-cache-dir -r install_requirements.txt \
 && python setup.py bdist_wheel \
 && pip install --no-cache-dir dist/*.whl

# --- JavaScript runtime required by yt-dlp for YouTube ---
# Placed after the CTranslate2 build so those cached layers are reused.
# Installs the deno binary to /usr/local/bin (already on PATH).
RUN apt-get update && apt-get install -y --no-install-recommends curl unzip \
 && rm -rf /var/lib/apt/lists/* \
 && curl -fsSL https://deno.land/install.sh | DENO_INSTALL=/usr/local sh -s -- -y \
 && deno --version

# --- Project requirements (faster-whisper, yt-dlp[default], ...) ---
# ctranslate2 is NOT listed here: the CUDA build above already satisfies
# faster-whisper's dependency, so pip keeps it.
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# --- Application execution ---
# The code is a package ("from app.job import ..."), so it lives in /app/app
# and runs as a module from /app.
WORKDIR /app
COPY app /app/app

ENTRYPOINT ["python", "-m", "app.main"]