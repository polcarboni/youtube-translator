import subprocess
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000


def extract_audio(video: Path, wav_path: Path) -> None:
    """Video -> 16 kHz mono 16-bit WAV (what Whisper expects)."""
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
         "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(wav_path)],
        check=True,
    )


def find_quiet_cut(samples: np.ndarray, sample_rate: int, window_seconds: float, frame_ms: int = 20) -> int:
    """Index of the quietest moment within the last `window_seconds` of `samples`.

    Splits that window into short frames, measures loudness (RMS) of each and
    returns the middle of the quietest one, so a chunk ends in a pause, not mid-word.
    """
    frame = int(sample_rate * frame_ms / 1000)
    window = min(int(window_seconds * sample_rate), len(samples))
    start = len(samples) - window
    n_frames = window // frame
    if n_frames == 0:
        return len(samples)

    tail = samples[start:start + n_frames * frame].astype(np.float32).reshape(n_frames, frame)
    rms = np.sqrt(np.mean(tail ** 2, axis=1))
    quietest = int(np.argmin(rms))
    return start + quietest * frame + frame // 2