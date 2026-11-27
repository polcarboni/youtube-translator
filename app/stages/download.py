import logging
import math
import subprocess
from pathlib import Path

import yt_dlp
from yt_dlp.utils import download_range_func

from app.job import Job
from app.workspace import Workspace

logger = logging.getLogger("download")


def check_range(start: float, end: float | None, length: float | None):
    """Fit start/end to the video length. Returns (start, end) in seconds."""
    if length is None:  # unknown length (e.g. a live stream): trust the values
        return start, end
    if start >= length:
        raise ValueError(f"--start ({start:g}s) is beyond the end of the video ({length:g}s)")
    if end is not None and end > length:
        logger.warning("--end (%gs) is beyond the end of the video, using %gs", end, length)
    if end is None or end > length:
        end = length
    return start, end


def probe_duration(path: Path) -> float:
    """Length of a media file in seconds, as reported by ffprobe."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True,
    )
    return float(out.stdout)


def run(url: str, videos_root: Path, start: float = 0.0, end: float | None = None,
        fast_cut: bool = False) -> str:
    """Download start..end of the video to <videos_root>/<id>/source.mp4, return the video id."""
    options = {
        # Prefer mp4 video + m4a audio; fall back to the best available
        "format": "bv*[height<=1080][vcodec^=avc1]+ba[ext=m4a]/bv*[height<=1080]+ba/b",
        "merge_output_format": "mp4",
        # Make sure the result is always mp4, even when the fallback picks webm
        "postprocessors": [{"key": "FFmpegVideoRemuxer", "preferedformat": "mp4"}],
        "outtmpl": str(videos_root / "%(id)s" / "source.%(ext)s"),
        "noplaylist": True,
    }

    with yt_dlp.YoutubeDL(options) as ydl:
        info = ydl.extract_info(url, download=False)  # info only, no video data yet
        length = info.get("duration")
        start, end = check_range(start, end, length)
        if start > 0 or end != length:  # only part of the video
            ydl.params["download_ranges"] = download_range_func(None, [(start, end or math.inf)])
            # Exact cut re-encodes the clip (slow); fast cut copies it from the nearest keyframe
            ydl.params["force_keyframes_at_cuts"] = not fast_cut
        ydl.process_ie_result(info, download=True)

    video_id = info["id"]
    ws = Workspace(videos_root / video_id)
    job = Job(ws.job_file)
    job["url"] = url
    job["title"] = info.get("title", video_id)
    job["start"] = start
    job["end"] = end
    # Length of the clip. A fast cut starts at a keyframe, so measure the real file.
    if fast_cut:
        job["duration"] = probe_duration(ws.source_video)
    else:
        job["duration"] = end - start if end is not None else None

    logger.info("Downloaded '%s' -> %s", job["title"], ws.source_video)
    return video_id