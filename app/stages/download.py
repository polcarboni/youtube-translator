import logging
from pathlib import Path

import yt_dlp

from app.job import Job
from app.workspace import Workspace

logger = logging.getLogger("download")


def run(url: str, videos_root: Path) -> str:
    """Download the video to <videos_root>/<id>/source.mp4 and return the video id."""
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
        info = ydl.extract_info(url, download=True)

    video_id = info["id"]
    ws = Workspace(videos_root / video_id)
    job = Job(ws.job_file)
    job["url"] = url
    job["title"] = info.get("title", video_id)
    job["duration"] = info.get("duration")

    logger.info("Downloaded '%s' -> %s", job["title"], ws.source_video)
    return video_id