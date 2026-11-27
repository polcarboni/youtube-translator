"""Clips -> full dub track per language, then mux video + all audio + all subtitles into output.mkv."""

import logging
import subprocess
import wave
import re

from app.stages.translate import NLLB_CODES
from app.utils.segments import read_jsonl

logger = logging.getLogger("assemble")

def safe_filename(title: str) -> str:
    """Remove characters that are invalid or awkward in file names."""
    return re.sub(r'[\\/:*?"<>|]+', "", title).strip() or "output"


def write_silence(out, frames: int) -> None:
    block = 48000
    while frames > 0:
        n = min(frames, block)
        out.writeframes(b"\x00\x00" * n)  # 16-bit mono
        frames -= n


def build_dub(ws, lang: str, total_seconds: float) -> None:
    """Place every clip at its start time on a silent track, writing sequentially (low memory)."""
    clip_dir = ws.tts_dir(lang)
    manifest = read_jsonl(clip_dir / "manifest.jsonl")

    with wave.open(str(clip_dir / manifest[0]["file"]), "rb") as first:
        params = first.getparams()
    rate = params.framerate

    with wave.open(str(ws.dub(lang)), "wb") as out:
        out.setparams(params)
        position = 0  # in frames
        for item in manifest:
            start = int(item["start"] * rate)
            if start < position:  # previous clip ran long: start right after it
                logger.warning("Sentence %d shifted by %.2fs", item["id"], (position - start) / rate)
                start = position
            write_silence(out, start - position)
            with wave.open(str(clip_dir / item["file"]), "rb") as clip:
                n = clip.getnframes()
                out.writeframes(clip.readframes(n))
            position = start + n
        write_silence(out, int(total_seconds * rate) - position)


def track_language(lang: str) -> str:
    """'de' -> 'deu': 3-letter code for track labels. MP4 drops 2-letter codes, MKV takes both."""
    if lang == "ar":
        return "ara"  # NLLB uses 'arb' (Standard Arabic); the track label code is 'ara'
    return NLLB_CODES[lang][:3] if lang in NLLB_CODES else lang


def probe_codec(path, stream: str) -> str:
    """Codec of the first stream of a kind, e.g. 'h264' for stream 'v', 'aac' for 'a'."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", f"{stream}:0",
         "-show_entries", "stream=codec_name", "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True,
    )
    return out.stdout.strip()


def run(ws, job, targets, output_name=None, single_audio=False, fmt="mkv"):
    src = job["source_lang"]
    targets = [t for t in targets if t != src]
    # Keep the original audio unless --single-audio. Exception: if the only target is the
    # source language there's no dub, so the original is the one track.
    keep_original = not single_audio or not targets
    total = job.get("duration") or 0

    for tgt in targets:
        logger.info("Building dub track for %s", tgt)
        build_dub(ws, tgt, total)

    # Inputs: 0 = source video, then one dub per target, then subtitles (source first)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(ws.source_video)]
    for tgt in targets:
        cmd += ["-i", str(ws.dub(tgt))]
    # MKV holds the subtitles; browsers ignore subtitles inside an MP4 (they get .vtt files)
    srt_files = [(src, ws.transcript_srt(src))] + [(t, ws.translation_srt(t)) for t in targets]
    subs = srt_files if fmt == "mkv" else []
    for _, path in subs:
        cmd += ["-i", str(path)]

    cmd += ["-map", "0:v"]
    if keep_original:
        cmd += ["-map", "0:a"]
    for i in range(len(targets)):
        cmd += ["-map", f"{1 + i}:a"]
    for i in range(len(subs)):
        cmd += ["-map", f"{1 + len(targets) + i}:s"]

    # Copy what the format can hold as is, encode the rest. Browsers need H.264 video
    # and AAC audio in an MP4, so other codecs (e.g. VP9/Opus from webm) are re-encoded.
    copy_video = fmt == "mkv" or probe_codec(ws.source_video, "v") == "h264"
    copy_original = fmt == "mkv" or probe_codec(ws.source_video, "a") == "aac"
    cmd += ["-c:v", "copy" if copy_video else "libx264"]
    cmd += ["-c:a", "aac", "-b:a", "160k"]
    if keep_original and copy_original:
        cmd += ["-c:a:0", "copy"]
    if fmt == "mkv":
        cmd += ["-c:s", "srt"]
    else:
        cmd += ["-movflags", "+faststart"]  # index at the start: browsers can play while loading

    first_dub = 0
    if keep_original:
        cmd += ["-metadata:s:a:0", f"language={track_language(src)}", "-metadata:s:a:0", "title=Original"]
        first_dub = 1
    for i, tgt in enumerate(targets, first_dub):
        cmd += [f"-metadata:s:a:{i}", f"language={track_language(tgt)}", f"-metadata:s:a:{i}", f"title={tgt} (dub)"]
    for i, (lang, _) in enumerate(subs):
        cmd += [f"-metadata:s:s:{i}", f"language={track_language(lang)}"]

    name = safe_filename(output_name or job.get("title", "output"))
    output = ws.root / f"{name}.{fmt}"
    cmd.append(str(output))
    subprocess.run(cmd, check=True)
    outputs = [output.name]

    if fmt == "mp4":
        # Browsers show subtitles only from separate WebVTT files: <name>.<lang>.vtt
        for lang, srt in srt_files:
            vtt = ws.root / f"{name}.{lang}.vtt"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(srt), str(vtt)], check=True)
            outputs.append(vtt.name)
    job["outputs"] = outputs
    logger.info("Output: %s", output)