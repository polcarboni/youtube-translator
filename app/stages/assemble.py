"""Clips -> full dub track per language, then mux video + all audio + all subtitles into output.mkv."""

import logging
import subprocess
import wave
import re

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


def run(ws, job, targets, output_name=None, single_audio=False, fmt="mkv"):
    if fmt != "mkv":
        raise NotImplementedError(f"--format {fmt} is not supported yet")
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
    subs = [(src, ws.transcript_srt(src))] + [(t, ws.translation_srt(t)) for t in targets]
    for _, path in subs:
        cmd += ["-i", str(path)]

    cmd += ["-map", "0:v"]
    if keep_original:
        cmd += ["-map", "0:a"]
    for i in range(len(targets)):
        cmd += ["-map", f"{1 + i}:a"]
    for i in range(len(subs)):
        cmd += ["-map", f"{1 + len(targets) + i}:s"]

    # Copy video (and original audio if kept), encode dubs to AAC
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-c:s", "srt"]
    if keep_original:
        cmd += ["-c:a:0", "copy"]

    first_dub = 0
    if keep_original:
        cmd += ["-metadata:s:a:0", f"language={src}", "-metadata:s:a:0", "title=Original"]
        first_dub = 1
    for i, tgt in enumerate(targets, first_dub):
        cmd += [f"-metadata:s:a:{i}", f"language={tgt}", f"-metadata:s:a:{i}", f"title={tgt} (dub)"]
    for i, (lang, _) in enumerate(subs):
        cmd += [f"-metadata:s:s:{i}", f"language={lang}"]

    name = safe_filename(output_name or job.get("title", "output"))
    output = ws.root / f"{name}.mkv"
    cmd.append(str(output))
    subprocess.run(cmd, check=True)
    job["outputs"] = [output.name]
    logger.info("Output: %s", output)