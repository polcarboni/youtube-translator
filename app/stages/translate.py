"""Sentences -> translated sentences (translation.<lang>.jsonl + .srt), one file per target."""

import logging
import os

import ctranslate2
from huggingface_hub import snapshot_download
from transformers import AutoTokenizer

from app.utils.segments import read_jsonl, write_jsonl
from app.utils.subtitles import write_srt

logger = logging.getLogger("translate")

# ISO 639-1 (what Whisper returns) -> NLLB code. Extend as needed.
NLLB_CODES = {
    "ar": "arb_Arab", "cs": "ces_Latn", "de": "deu_Latn", "el": "ell_Grek", "en": "eng_Latn",
    "es": "spa_Latn", "fr": "fra_Latn", "hi": "hin_Deva", "it": "ita_Latn", "ja": "jpn_Jpan",
    "ko": "kor_Hang", "nl": "nld_Latn", "pl": "pol_Latn", "pt": "por_Latn", "ro": "ron_Latn",
    "ru": "rus_Cyrl", "sv": "swe_Latn", "tr": "tur_Latn", "uk": "ukr_Cyrl", "zh": "zho_Hans",
}


def run(ws, job, targets):
    src = job["source_lang"]
    sentences = read_jsonl(ws.transcript(src))

    # Pre-converted CTranslate2 model (no torch); tokenizer from the original model
    repo = os.getenv("TRANSLATION_MODEL", "JustFrederik/nllb-200-distilled-600M-ct2-float16")
    tokenizer_repo = os.getenv("TRANSLATION_TOKENIZER", "facebook/nllb-200-distilled-600M")
    device = os.getenv("TRANSLATION_DEVICE", "cuda")
    compute_type = os.getenv("TRANSLATION_COMPUTE_TYPE", "float16")
    model_dir = os.getenv("TRANSLATION_MODEL_DIR", "/data/models")

    logger.info("Loading %s on %s (%s)", repo, device, compute_type)
    translator = ctranslate2.Translator(
        snapshot_download(repo, cache_dir=model_dir), device=device, compute_type=compute_type
    )
    tokenizer = AutoTokenizer.from_pretrained(tokenizer_repo, src_lang=NLLB_CODES[src], cache_dir=model_dir)

    source_tokens = [tokenizer.convert_ids_to_tokens(tokenizer.encode(s["text"])) for s in sentences]

    for tgt in targets:
        if tgt == src:
            continue
        code = NLLB_CODES[tgt]
        logger.info("Translating %d sentences %s -> %s", len(sentences), src, tgt)
        results = translator.translate_batch(
            source_tokens,
            target_prefix=[[code]] * len(source_tokens),
            beam_size=4,
            max_batch_size=16,
        )

        translated = []
        for s, r in zip(sentences, results):
            tokens = r.hypotheses[0][1:]  # drop the target language token
            text = tokenizer.decode(tokenizer.convert_tokens_to_ids(tokens), skip_special_tokens=True)
            translated.append({"id": s["id"], "text": text})

        write_jsonl(ws.translation(tgt), translated)
        write_srt(ws.translation_srt(tgt), [
            {"start": s["start"], "end": s["end"], "text": t["text"]} for s, t in zip(sentences, translated)
        ])