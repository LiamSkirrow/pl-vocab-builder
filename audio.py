"""Generate and cache Polish word pronunciations with a local Piper voice."""
from __future__ import annotations

import hashlib
import threading
import unicodedata
import wave
from pathlib import Path

VOICE_NAME = "pl_PL-gosia-medium"
VOICE_FILE = Path(__file__).resolve().parent / "voices" / f"{VOICE_NAME}.onnx"
CACHE_DIR = Path(__file__).resolve().parent / "audio_cache"
_lock = threading.Lock()
_voice = None


def ensure_audio(word: str) -> Path:
    """Return a stable WAV path for the exact Polish headword."""
    normalized = unicodedata.normalize("NFC", word.strip())
    if not normalized:
        raise ValueError("Cannot generate pronunciation for an empty word")
    digest = hashlib.sha256(f"{VOICE_NAME}:{normalized}".encode("utf-8")).hexdigest()[:16]
    destination = CACHE_DIR / f"pl_{digest}.wav"
    with _lock:
        if destination.is_file() and destination.stat().st_size > 44:
            return destination
        if not VOICE_FILE.is_file() or not VOICE_FILE.with_suffix(".onnx.json").is_file():
            raise RuntimeError("Polish voice is missing. Download pl_PL-gosia-medium into the voices folder.")
        try:
            from piper import PiperVoice
        except ImportError as exc:
            raise RuntimeError("Piper TTS is not installed in this Python environment.") from exc
        global _voice
        if _voice is None:
            _voice = PiperVoice.load(str(VOICE_FILE))
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        temporary = destination.with_suffix(".tmp")
        try:
            with wave.open(str(temporary), "wb") as output:
                _voice.synthesize_wav(normalized, output)
            with wave.open(str(temporary), "rb") as sample:
                if sample.getnframes() == 0:
                    raise RuntimeError("The voice produced an empty recording")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
        return destination
