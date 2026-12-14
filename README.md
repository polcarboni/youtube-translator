# youtube-translator

Dubs and subtitles videos into other languages, fully local on an NVIDIA Jetson:
download (yt-dlp, any site it supports) → transcribe (faster-whisper) → translate
(NLLB-200 on CTranslate2) → speak (Piper TTS) → MKV or browser-ready MP4 + WebVTT.

# Requirements and Settings

The setup is specific to NVIDIA Jetson (Orin) and needs the following:

Tested on:
- Jetson Orin NX, L4T R36.5.2 (Jetpack 6.x)
- Base Image: `nvcr.io/nvidia/l4t-jetpack:r36.4.0`
- CUDA 12.6, cuDNN 9, Python 3.11 from the deadsnakes PPA (containerized)
- CTranslate2 4.9.0 built from source (CUDA arch 87), CMake from pip (>=3.27,<4)
- ffmpeg 4.4.2 (Ubuntu apt), yt-dlp 2026.11.23

> 🚧 **Work in progress:** built for my own use, so it only runs on the hardware above.
> Planned: generic builds for other devices, and an option to use hosted services instead
> of self-hosting (needs your own API keys, may cost money).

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
Make sure there is swap available (`free -h`), because the CTranslate2 compile is heavy (`ninja -j2`).

Recommended: build a tagged release, which also runs the smoke test (see [Releases](#releases)):

```bash
scripts/release.sh v0.1.0
```

Or build by hand from the project root (no test):

```bash
docker build -f docker/Dockerfile -t youtube-translator:stable .
```

`docker compose` always runs `youtube-translator:stable`.

## Testing

CUDA is visible in the base image:

```bash
docker run --rm -it nvcr.io/nvidia/l4t-jetpack:r36.4.0 \
  bash -c "nvcc --version && ls /usr/local/cuda/lib64 | grep -E 'cudart|cublas' && ls /usr/lib/aarch64-linux-gnu | grep cudnn | head"
```

CTranslate2 sees the GPU in our image:

```bash
docker run --rm --entrypoint python youtube-translator:stable -c "import ctranslate2 as c; print(c.__version__, c.get_cuda_device_count(), c.get_supported_compute_types('cuda'))"
```

Expected: `4.9.0 1 {... 'float16', 'int8_float16' ...}`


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

## Testing a build

```bash
scripts/smoke-test.sh --live                        # current ./app code on the :dev image
scripts/smoke-test.sh youtube-translator:v0.1.0     # an image exactly as built
```

It translates the first 10 s of a short video and checks the output. Exit code 0 = passed.

## Releases

```bash
git tag v0.1.0
scripts/release.sh v0.1.0
```

Builds `youtube-translator:v0.1.0` from the tagged commit, runs the smoke test, and only if
it passes tags it as `youtube-translator:stable`, the version other programs should use.
A failed release leaves `:stable` unchanged. Rollback:
`docker tag youtube-translator:<older tag> youtube-translator:stable`.

Exit codes of the translator: `0` done, `2` invalid options, `1` failed (e.g. video
unavailable). The produced files are listed in `data/videos/<id>/job.json` under `outputs`.

## Gotchas
- Ubuntu 22.04 ships CMake 3.22 and CTranslate2 needs >=3.24, so CMake is installed via pip.
- Don't put `ctranslate2` in `requirements.txt`, pip could replace the CUDA build with a PyPI wheel.
- Don't copy exact pins from another machine (`av==18.1.0` didn't exist for Python 3.10).

## Not tested yet
- Other JetPack versions or other Jetson models (Orin Nano/AGX may need a different `CMAKE_CUDA_ARCHITECTURES`, 87 is for Orin)

## License

The code in this repository is under the [MIT License](LICENSE).

The models it downloads at runtime have their own licenses, check them before use:
- NLLB-200 (translation): CC-BY-NC 4.0, **non-commercial use only**
- Whisper / faster-whisper (transcription): MIT
- Piper voices (speech): differs per voice, see each voice's model card

Only download and translate videos you have the right to use, and respect the terms of
the site they come from.