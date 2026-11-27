"""Audio -> word-level transcript (asr.<lang>.jsonl).

The audio is processed in chunks: the size is chosen from free memory before
each chunk, and every cut is placed at the quietest moment near its end.
"""

import logging
import os
import wave

import numpy as np
from faster_whisper import WhisperModel
from huggingface_hub import snapshot_download

from app.memory import ChunkPlanner, MemoryWatch
from app.utils.audio import SAMPLE_RATE, extract_audio, find_quiet_cut
from app.utils.segments import write_jsonl

logger = logging.getLogger("transcribe")

CUT_WINDOW = float(os.getenv("CHUNK_CUT_WINDOW_SECONDS", "10"))  # where to look for a pause


def load_model() -> WhisperModel:
    name = os.getenv("WHISPER_MODEL", "medium")
    device = os.getenv("WHISPER_DEVICE", "cuda")
    compute_type = os.getenv("WHISPER_COMPUTE_TYPE", "float16")
    model_dir = os.getenv("WHISPER_MODEL_DIR", "/data/models")

    # Download ourselves (with progress bar); faster-whisper would hide it
    repo = name if "/" in name else f"Systran/faster-whisper-{name}"
    path = snapshot_download(
        repo,
        cache_dir=model_dir,
        allow_patterns=["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"],
    )

    logger.info("Loading Whisper '%s' on %s (%s)", name, device, compute_type)
    return WhisperModel(path, device=device, compute_type=compute_type)


def run(ws, job, targets):
    if not ws.audio_16k.exists():
        logger.info("Extracting audio -> %s", ws.audio_16k)
        extract_audio(ws.source_video, ws.audio_16k)

    model = load_model()
    planner = ChunkPlanner()  # created after loading, so the model's memory is already taken

    language = None  # detected on the first chunk, then fixed
    words = []

    with wave.open(str(ws.audio_16k), "rb") as wav:
        total_frames = wav.getnframes()
        position = 0  # in samples

        while position < total_frames:
            # 1. Read the next chunk, sized from free memory
            wanted = int(planner.next_chunk_seconds() * SAMPLE_RATE)
            if total_frames - (position + wanted) < CUT_WINDOW * SAMPLE_RATE:
                wanted = total_frames - position  # don't leave a tiny last chunk
            wav.setpos(position)
            samples = np.frombuffer(wav.readframes(wanted), dtype=np.int16)

            # 2. Unless it's the last chunk, end it at the quietest moment near the end
            if position + len(samples) < total_frames:
                samples = samples[:find_quiet_cut(samples, SAMPLE_RATE, CUT_WINDOW)]

            offset = position / SAMPLE_RATE
            seconds = len(samples) / SAMPLE_RATE
            audio = samples.astype(np.float32) / 32768.0

            # 3. Transcribe, measuring how much memory this chunk needed
            with MemoryWatch() as watch:
                segments, info = model.transcribe(
                    audio,
                    language=language,
                    word_timestamps=True,
                    vad_filter=False,                  # onnxruntime VAD crashes on some Jetson builds
                    condition_on_previous_text=False,  # fewer repetition loops
                    beam_size=5,
                )
                if language is None:
                    language = info.language
                    logger.info("Detected language: %s (p=%.2f)", language, info.language_probability)

                for segment in segments:  # transcription happens while iterating
                    for w in segment.words or []:
                        words.append({
                            "start": round(offset + w.start, 3),
                            "end": round(offset + w.end, 3),
                            "word": w.word,
                            "prob": round(w.probability, 3),
                        })

            planner.update(watch.peak_bytes, seconds)
            position += len(samples)
            logger.info("Transcribed %.0f / %.0f s (%d words)",
                        position / SAMPLE_RATE, total_frames / SAMPLE_RATE, len(words))

    write_jsonl(ws.asr(language), words)
    job["source_lang"] = language