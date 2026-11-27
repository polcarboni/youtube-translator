import argparse
import logging
from pathlib import Path

from app.job import Job
from app.utils.logging_setup import setup_logging
from app.utils.timefmt import parse_time
from app.workspace import Workspace
from app.stages import download, transcribe, segment, translate, synthesize, assemble

VIDEOS_ROOT = Path("/data/videos")

logger = logging.getLogger("main")


def output_name(value: str) -> str:
    """Check --output-name: a plain file name, no folders."""
    if "/" in value or "\\" in value or value in (".", ".."):
        raise argparse.ArgumentTypeError(f"must be a name, not a path: {value!r}")
    return value


def time_value(value: str) -> float:
    """Check --start / --end: a time like 90, 1:30 or 1:02:30."""
    try:
        return parse_time(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not a time: {value!r} (use 90, 1:30 or 1:02:30)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--targets", required=True, help="Comma-separated, e.g. de,it")
    parser.add_argument("--output-name", type=output_name,
                        help="Output file name without extension (default: video title)")
    parser.add_argument("--start", type=time_value, default=0.0,
                        help="Where to start, e.g. 90 or 1:30 (default: start of the video)")
    parser.add_argument("--end", type=time_value,
                        help="Where to stop, e.g. 120 or 2:00 (default: end of the video)")
    parser.add_argument("--single-audio", action="store_true",
                        help="Only one audio track: the dub of the first --targets language, no original audio")
    parser.add_argument("--fast-cut", action="store_true",
                        help="Cut at the nearest keyframe instead of exactly: much faster, "
                             "but the clip may start a few seconds early")
    parser.add_argument("--format", choices=["mkv", "mp4"], default="mkv",
                        help="Output file format: mkv (all tracks, any player) or "
                             "mp4 (for browsers, subtitles as separate .vtt files)")
    args = parser.parse_args()
    if args.end is not None and args.end <= args.start:
        parser.error(f"--end ({args.end:g}s) must be after --start ({args.start:g}s)")
    targets = args.targets.split(",")

    setup_logging()

    if args.single_audio and len(targets) > 1:
        logger.warning("--single-audio: using '%s', ignoring %s", targets[0], ", ".join(targets[1:]))
        targets = targets[:1]

    logger.info("Download")
    try:
        video_id = download.run(args.url, VIDEOS_ROOT, args.start, args.end, args.fast_cut)
    except ValueError as e:  # range doesn't fit the video
        parser.error(str(e))

    ws = Workspace(VIDEOS_ROOT / video_id)
    job = Job(ws.job_file)

    logger.info("Transcribe")
    transcribe.run(ws, job, targets)

    logger.info("Segment")
    segment.run(ws, job, targets)

    logger.info("Translate")
    translate.run(ws, job, targets)

    logger.info("Synthesize")
    synthesize.run(ws, job, targets)

    logger.info("Assemble")
    assemble.run(ws, job, targets, args.output_name, args.single_audio, args.format)

    logger.info("Done: %s", ws.root)


if __name__ == "__main__":
    main()