"""Speech-to-text with word-level timestamps (faster-whisper)."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import numpy as np

# quiet the harmless Hugging Face cache warnings on Windows
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("HF_HUB_DISABLE_IMPLICIT_TOKEN", "1")


def load_audio(video: Path, sr: int = 16000) -> np.ndarray:
    """Decode the audio track to 16 kHz mono float32 with FFmpeg.

    Done here instead of inside faster-whisper so we don't depend on a
    particular PyAV version (newer PyAV releases break faster-whisper's decoder).
    """
    cmd = ["ffmpeg", "-v", "error", "-nostdin", "-i", str(video),
           "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def transcribe(video: Path, cache: Path, model_size: str = "base", language: str | None = None,
               log=print) -> list[dict]:
    """Return a list of segments: {start, end, text, words:[{start,end,word}]}.

    Results are cached to `cache` (JSON) so re-runs on the same video are instant.
    """
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))

    import warnings
    warnings.filterwarnings("ignore", module="huggingface_hub")
    from faster_whisper import WhisperModel

    try:
        import ctranslate2
        device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
    except Exception:
        device = "cpu"
    compute = "float16" if device == "cuda" else "int8"

    audio = load_audio(video)
    total = len(audio) / 16000
    log(f"   audio is {total/60:.1f} min long, transcribing on {device} (first run downloads the model)")

    model = WhisperModel(model_size, device=device, compute_type=compute)
    segments, info = model.transcribe(
        audio, language=language, word_timestamps=True, vad_filter=True, beam_size=5
    )
    out = []
    next_report = 0.1
    for s in segments:
        words = [
            {"start": round(w.start, 3), "end": round(w.end, 3), "word": w.word.strip()}
            for w in (s.words or []) if w.word.strip()
        ]
        out.append({"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip(), "words": words})
        if total and s.end / total >= next_report:
            log(f"   transcribed {s.end/60:.1f} / {total/60:.1f} min ({s.end/total:.0%})")
            next_report = min(1.0, s.end / total + 0.1)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out
