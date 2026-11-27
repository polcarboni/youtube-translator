from pathlib import Path

from app.utils.timefmt import srt_time


def write_srt(path: Path, entries: list[dict]) -> None:
    """entries: dicts with start, end, text."""
    with open(path, "w", encoding="utf-8") as f:
        for i, e in enumerate(entries, 1):
            f.write(f"{i}\n{srt_time(e['start'])} --> {srt_time(e['end'])}\n{e['text']}\n\n")