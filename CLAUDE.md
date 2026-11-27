# youtube-translator

Dubs and subtitles videos into other languages, running locally on an NVIDIA Jetson
(Orin, JetPack 6, CUDA). Any site supported by yt-dlp works, not only YouTube.

## Pipeline (`app/main.py`)
download (yt-dlp) → transcribe (faster-whisper, CUDA) → segment → translate
(NLLB-200 on CTranslate2) → synthesize (Piper TTS) → assemble (ffmpeg)

Output goes to `/data/videos/<video_id>/`: transcripts/translations (`.jsonl`, `.srt`),
`dub.<lang>.wav`, and `<name>.mkv` (all tracks) or `<name>.mp4` + `<name>.<lang>.vtt`
(`--format mp4`, for browsers). `job.json` lists the produced files under `outputs`.

## Layout
| Path | What |
|---|---|
| `app/main.py` | CLI entry point, runs the stages in order |
| `app/stages/` | One module per stage, each has `run(...)` |
| `app/workspace.py` | All file paths for one video |
| `app/job.py` | `job.json`: per-video state shared between stages |
| `app/utils/` | Audio, subtitles, segments, time formatting, logging |
| `config/default.env` | Operator settings (models, devices, limits) |
| `config/voices.yaml` | Piper voice per language |
| `docker/Dockerfile` | Base `l4t-jetpack:r36.4.0`, CTranslate2 built from source |
| `scripts/smoke-test.sh` | Short end-to-end run + checks (`--live` = current `./app`) |
| `scripts/release.sh` | Tag → image `:vX.Y.Z` → smoke test → `:stable` |
| `docker-compose.dev.yml` | Dev: mounts `./app`, image `:dev`, no rebuild per change |
| `usage-stats/monitor.sh` | Logs Jetson resource usage to CSV |

## Run
    docker compose run --rm translator --url <URL> --targets de,it
    docker compose -f docker-compose.dev.yml run --rm translator --url <URL> --targets de   # dev

All options: README "Usage". Test: `scripts/smoke-test.sh --live`.

## CLI contract (other programs rely on it; keep it stable)
- Options as in the README; the program validates its own input.
- Exit codes: `0` done, `2` invalid options, `1` failed.
- Result files listed in `job.json` → `outputs`.
- Changing any of this is a breaking change: bump the version accordingly.

## Release
`git tag vX.Y.Z` → `scripts/release.sh vX.Y.Z`. Only an image that passed the smoke test
becomes `youtube-translator:stable`. Push the tag only after the release passed.

## Design rules
- The repo stays generic and works on its own: no host names, IPs, tokens or
  deployment-specific limits in the code. Those go in env files that aren't committed.
- Env file = operator settings. CLI/API options = per-job settings.
- Each module reads its own settings with `os.getenv("NAME", default)`;
  the defaults must match `config/default.env`.
- The program checks its own input; it never trusts a caller to do it.
- Dev and prod are kept apart (separate image tags, compose project names and data folders).
  Prod only ever runs a tagged release.
- Don't add `ctranslate2` to `requirements.txt` (pip would replace the CUDA build).

## Working rules
- Make small changes, one at a time. Show the diff and wait for approval before the next step.
- Never write a whole feature in one go.
- Heavy or system commands (docker build, sudo) are run by the user. Explain what
  each one does and what output to expect.

## Git
- One topic per commit. Subject: `type: verb + what` (~50 chars), where type is
  `feat`/`fix`/`docs`/`chore`. Details go in the body.
- Feature branches are merged into `main` locally (no PRs). Ask before pushing.
- Never commit secrets, `.env`, `data/`, `models/`, logs or CSVs.
