"""All file paths for one video, in one place."""

from __future__ import annotations

from pathlib import Path


class Workspace:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.work_dir.mkdir(exist_ok=True)

    # --- shared files ---
    @property
    def job_file(self) -> Path:
        return self.root / "job.json"

    @property
    def log_file(self) -> Path:
        return self.root / "run.log"

    @property
    def source_video(self) -> Path:
        return self.root / "source.mp4"

    @property
    def work_dir(self) -> Path:
        return self.root / "work"

    @property
    def audio_16k(self) -> Path:
        return self.work_dir / "audio_16k.wav"

    @property
    def chunks(self) -> Path:
        return self.work_dir / "chunks.json"

    @property
    def diarization(self) -> Path:
        return self.root / "diarization.rttm"

    @property
    def speakers(self) -> Path:
        return self.root / "speakers.json"

    @property
    def output_video(self) -> Path:
        return self.root / "output.mkv"

    # --- per-language files ---
    def asr(self, lang: str) -> Path:
        return self.root / f"asr.{lang}.jsonl"

    def transcript(self, lang: str) -> Path:
        return self.root / f"transcript.{lang}.jsonl"

    def transcript_srt(self, lang: str) -> Path:
        return self.root / f"transcript.{lang}.srt"

    def translation(self, lang: str) -> Path:
        return self.root / f"translation.{lang}.jsonl"

    def translation_srt(self, lang: str) -> Path:
        return self.root / f"translation.{lang}.srt"

    def tts_dir(self, lang: str) -> Path:
        return self.root / f"tts.{lang}"

    def dub(self, lang: str) -> Path:
        return self.root / f"dub.{lang}.wav"