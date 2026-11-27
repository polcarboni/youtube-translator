# Requirements and Settings

The current configration is not portable and requires the following configuration:

Tested on:
- Jetson Orin NX, L4T R36.5.2 (Jetpack 6.x)
- Base Image: `nvcr.io/nvidia/l4t-jetpack:r36.4.0`
- CUDA 12.6, cuDNN 9, Python 3.10 (containerized)
- CTranslate2 4.8.5 built from source (CUDA arch 87), CMake from pip (>=3.27,<4)
- ffmpeg 4.4.2 (Ubuntu apt), yt-dlp 2026.10.21

# Installation

### 1. Docker runtime (host)
Edit `/etc/docker/daemon.json` and add `"default-runtime": "nvidia"`, keeping the existing `runtimes` block:

```json
{
    "default-runtime": "nvidia",
    "runtimes": {
        "nvidia": {
            "args": [],
            "path": "nvidia-container-runtime"
        }
    }
}
```

Then check the syntax, restart and confirm the change:

```bash
python3 -m json.tool /etc/docker/daemon.json
sudo systemctl restart docker
docker info | grep -i "default runtime"
```

This way containers (and `docker build`) get CUDA support without passing `--runtime nvidia` every time.

### 2. Build
Make sure there is swap available (`free -h`), because the CTranslate2 compile is heavy (`ninja -j2`). Build from the project root:

```bash
docker build -f docker/Dockerfile -t youtube-translator .
```

## Testing

CUDA is visible in the base image:

```bash
docker run --rm -it nvcr.io/nvidia/l4t-jetpack:r36.4.0 \
  bash -c "nvcc --version && ls /usr/local/cuda/lib64 | grep -E 'cudart|cublas' && ls /usr/lib/aarch64-linux-gnu | grep cudnn | head"
```

CTranslate2 sees the GPU in our image:

```bash
docker run --rm youtube-translator python -c "import ctranslate2 as c; print(c.__version__, c.get_cuda_device_count(), c.get_supported_compute_types('cuda'))"
```

Expected: `4.8.5 1 {... 'float16', 'int8_float16' ...}`


## Add an Huggingface Token for faster download

...

## Usage

Translate a video (any site supported by yt-dlp) to German and Italian:

```bash
docker compose run --rm translator --url "https://www.youtube.com/watch?v=<id>" --targets de,it
```

The result goes to `data/videos/<id>/`.

| Option | Default | Meaning |
|---|---|---|
| `--url URL` | required | Video to translate |
| `--targets de,it` | required | Languages to dub into, comma-separated |
| `--output-name NAME` | video title | Output file name without extension (no folders) |
| `--start TIME` / `--end TIME` | whole video | Only process this part, e.g. `90`, `1:30`, `1:02:30` |
| `--fast-cut` | off | Cut at the nearest keyframe instead of exactly: much faster, may start a few seconds early |
| `--single-audio` | off | One audio track only: the dub of the first target, no original audio |
| `--format mkv\|mp4` | `mkv` | `mkv`: all tracks, any player. `mp4`: for browsers, subtitles as separate `.vtt` files |

Settings that apply to every job (models, devices, ...) are in `config/default.env`.

For development, `docker-compose.dev.yml` runs the code from `./app` directly, so code
changes need no rebuild:

```bash
docker compose -f docker-compose.dev.yml run --rm translator --url ... --targets de
```

## Gotchas
- Ubuntu 22.04 ships CMake 3.22 and CTranslate2 needs >=3.24, so CMake is installed via pip.
- Don't put `ctranslate2` in `requirements.txt`, pip could replace the CUDA build with a PyPI wheel.
- Don't copy exact pins from another machine (`av==18.1.0` didn't exist for Python 3.10).

## Not tested yet
- Whisper medium end to end (download + GPU inference)
- Other JetPack versions or other Jetson models (Orin Nano/AGX may need a different `CMAKE_CUDA_ARCHITECTURES`, 87 is for Orin)