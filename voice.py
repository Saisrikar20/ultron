"""Optional local voice I/O (STT via faster-whisper, TTS via pyttsx3) for Ultron."""

from __future__ import annotations

import tempfile
import wave
from pathlib import Path


def speak(text: str) -> None:
    """Speak text aloud using pyttsx3."""
    try:
        import pyttsx3
    except ImportError as exc:
        raise RuntimeError("Install pyttsx3 for TTS: pip install pyttsx3") from exc

    engine = pyttsx3.init()
    engine.say(text)
    engine.runAndWait()


def listen(duration: float = 5.0, sample_rate: int = 16000, model_size: str = "base") -> str:
    """Record audio from the microphone and transcribe it with faster-whisper."""
    try:
        import sounddevice as sd
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError(
            "Install sounddevice and faster-whisper for STT: pip install sounddevice faster-whisper"
        ) from exc

    audio = sd.rec(int(duration * sample_rate), samplerate=sample_rate, channels=1, dtype="int16")
    sd.wait()

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        tmp_path = Path(tmp.name)

    try:
        with wave.open(str(tmp_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(audio.tobytes())

        model = WhisperModel(model_size, device="auto", compute_type="int8")
        segments, _ = model.transcribe(str(tmp_path))
        return " ".join(seg.text.strip() for seg in segments).strip()
    finally:
        tmp_path.unlink(missing_ok=True)
