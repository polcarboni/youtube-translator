"""Translated sentences -> one WAV per sentence (tts.<lang>/), sped up to fit before the next sentence."""

import io
import logging
import os
import subprocess
import wave
from pathlib import Path

from huggingface_hub import hf_hub_download
from huggingface_hub.errors import EntryNotFoundError
from piper import PiperVoice

from app.utils.segments import read_jsonl, write_jsonl

logger = logging.getLogger("synthesize")

VOICES_DIR = Path(os.getenv("PIPER_VOICES_DIR", "/data/models/piper"))  # /data/models/piper/<lang>/*.onnx
GAP = float(os.getenv("TTS_GAP", "0.3"))                     # pause kept before the next sentence (s)
MAX_PIPER_SPEEDUP = float(os.getenv("TTS_MAX_PIPER_SPEEDUP", "1.3"))  # via Piper length_scale
MAX_ATEMPO = float(os.getenv("TTS_MAX_ATEMPO", "1.3"))       # extra speed-up via ffmpeg afterwards


# Default male voice per language (<locale>-<speaker>), downloaded on first use
# from https://huggingface.co/rhasspy/piper-voices
DEFAULT_VOICES = {
    "ar": "ar_JO-kareem",
    "cs": "cs_CZ-jirka",
    "de": "de_DE-thorsten",
    "en": "en_US-ryan",
    "es": "es_ES-davefx",
    "fr": "fr_FR-tom",
    "it": "it_IT-riccardo",
    "nl": "nl_BE-rdh",
    "pl": "pl_PL-darkman",
    "pt": "pt_BR-faber",
    "ro": "ro_RO-mihai",
    "ru": "ru_RU-denis",
}
QUALITIES = ["medium", "low", "x_low", "high"]  # tried in this order


def download_voice(lang: str) -> None:
    if lang not in DEFAULT_VOICES:
        raise FileNotFoundError(
            f"No default voice for '{lang}': put a Piper .onnx + .onnx.json into {VOICES_DIR / lang}"
        )
    locale, speaker = DEFAULT_VOICES[lang].split("-")
    for quality in QUALITIES:
        name = f"{locale}-{speaker}-{quality}"
        base = f"{locale.split('_')[0]}/{locale}/{speaker}/{quality}/{name}.onnx"
        try:
            for filename in (base, base + ".json"):
                hf_hub_download("rhasspy/piper-voices", filename, local_dir=VOICES_DIR / lang)
            logger.info("Downloaded voice %s", name)
            return
        except EntryNotFoundError:
            continue  # this quality doesn't exist for this speaker, try the next
    raise FileNotFoundError(f"Voice {DEFAULT_VOICES[lang]} not found in rhasspy/piper-voices")


def find_voice(lang: str) -> Path:
    """First .onnx under /data/models/piper/<lang>/ (any depth); downloads the default if none."""
    models = sorted((VOICES_DIR / lang).rglob("*.onnx"))
    if not models:
        download_voice(lang)
        models = sorted((VOICES_DIR / lang).rglob("*.onnx"))
    return models[0]


def synth(voice, text: str, length_scale: float) -> tuple[bytes, float]:
    """Return (wav bytes, duration in seconds)."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        voice.synthesize(text, w, length_scale=length_scale)
    buf.seek(0)
    with wave.open(buf, "rb") as r:
        duration = r.getnframes() / r.getframerate()
    return buf.getvalue(), duration


def speed_up(path: Path, tempo: float) -> None:
    tmp = path.with_suffix(".tmp.wav")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-filter:a", f"atempo={tempo:.4f}", str(tmp)],
        check=True,
    )
    tmp.replace(path)


def run(ws, job, targets):
    src = job["source_lang"]
    sentences = read_jsonl(ws.transcript(src))
    video_end = job.get("duration") or (sentences[-1]["end"] + 2 if sentences else 0)

    for tgt in targets:
        if tgt == src:
            continue
        texts = {t["id"]: t["text"] for t in read_jsonl(ws.translation(tgt))}
        voice_path = find_voice(tgt)
        logger.info("Voice for %s: %s", tgt, voice_path.name)
        voice = PiperVoice.load(str(voice_path))
        base_scale = voice.config.length_scale

        out_dir = ws.tts_dir(tgt)
        out_dir.mkdir(exist_ok=True)
        manifest = []

        for i, s in enumerate(sentences):
            text = texts.get(s["id"], "").strip()
            if not text:
                continue

            # Available time: until the next sentence starts, minus a breathing gap
            next_start = sentences[i + 1]["start"] if i + 1 < len(sentences) else video_end
            slot = max(next_start - s["start"] - GAP, 0.1)

            # 1. Normal speed; 2. if too long, ask Piper to speak faster (sounds better than atempo)
            scale = base_scale
            data, duration = synth(voice, text, scale)
            if duration > slot:
                scale = base_scale * max(slot / duration, 1 / MAX_PIPER_SPEEDUP)
                data, duration = synth(voice, text, scale)

            path = out_dir / f"{s['id']:04d}.wav"
            path.write_bytes(data)

            # 3. Still too long: speed up the audio itself
            tempo = 1.0
            if duration > slot:
                tempo = min(duration / slot, MAX_ATEMPO)
                speed_up(path, tempo)
                duration /= tempo
                if duration > slot:
                    logger.warning("Sentence %d still %.2fs too long", s["id"], duration - slot)

            manifest.append({
                "id": s["id"], "file": path.name, "start": s["start"], "slot": round(slot, 3),
                "duration": round(duration, 3), "length_scale": round(scale, 3), "atempo": round(tempo, 3),
            })

        write_jsonl(out_dir / "manifest.jsonl", manifest)
        logger.info("%s: %d clips in %s", tgt, len(manifest), out_dir)