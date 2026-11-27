"""Words -> sentences (transcript.<lang>.jsonl + .srt)."""

import logging
import os

from app.utils.segments import read_jsonl, write_jsonl
from app.utils.subtitles import write_srt

logger = logging.getLogger("segment")

# Characters that end a sentence (Latin, CJK, Arabic, Devanagari, Greek question mark)
SENTENCE_END = (".", "?", "!", "…", "。", "？", "！", "؟", "।", ";")
MAX_PAUSE = float(os.getenv("SEGMENT_MAX_PAUSE", "1.0"))        # seconds of silence that end a sentence
MAX_DURATION = float(os.getenv("SEGMENT_MAX_DURATION", "15.0"))  # longest allowed sentence


def run(ws, job, targets):
    lang = job["source_lang"]
    words = read_jsonl(ws.asr(lang))

    sentences = []
    current = []

    def flush():
        text = "".join(w["word"] for w in current).strip()
        if text:
            sentences.append({
                "id": len(sentences) + 1,
                "start": current[0]["start"],
                "end": current[-1]["end"],
                "text": text,
            })
        current.clear()

    for w in words:
        if current and (
            w["start"] - current[-1]["end"] > MAX_PAUSE
            or w["end"] - current[0]["start"] > MAX_DURATION
        ):
            flush()
        current.append(w)
        if w["word"].strip().endswith(SENTENCE_END):
            flush()
    if current:
        flush()

    write_jsonl(ws.transcript(lang), sentences)
    write_srt(ws.transcript_srt(lang), sentences)
    logger.info("%d words -> %d sentences", len(words), len(sentences))