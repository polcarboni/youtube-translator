import argparse
import logging
from pathlib import Path

from app.job import Job
from app.utils.logging_setup import setup_logging
from app.workspace import Workspace
from app.stages import download, transcribe, segment, translate, synthesize, assemble

VIDEOS_ROOT = Path("/data/videos")

logger = logging.getLogger("main")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--targets", required=True, help="Comma-separated, e.g. de,it")
    args = parser.parse_args()
    targets = args.targets.split(",")

    setup_logging()

    logger.info("Download")
    video_id = download.run(args.url, VIDEOS_ROOT)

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
    assemble.run(ws, job, targets)

    logger.info("Done: %s", ws.root)


if __name__ == "__main__":
    main()