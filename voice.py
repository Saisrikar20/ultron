"""Local native Windows mic (winmm.dll) + WSL2 Whistle STT + edge-tts neural voice for Ultron."""

from __future__ import annotations

import asyncio
import base64
import ctypes
from ctypes import wintypes
import io
import json
import math
import struct
import time
import urllib.request
import wave
from pathlib import Path
from typing import Any

DEFAULT_NEURAL_VOICE = "en-GB-RyanNeural"
WAVE_MAPPER = 0xFFFFFFFF

_VIRTUAL_MIC_WORDS = (
    "steam streaming",
    "stereo mix",
    "vb-audio",
    "cable output",
    "voicemeeter",
    "virtual",
    "what u hear",
)
_HEADSET_MIC_WORDS = (
    "headset",
    "headphone",
    "earphone",
    "hands-free",
    "handsfree",
    "airpods",
    "buds",
    "usb",
    "bluetooth",
    "external",
    "boom",
    "jbl",
    "sony",
    "bose",
    "hyperx",
    "logitech",
    "razer",
    "steelseries",
    "sennheiser",
    "corsair",
    "anker",
    "jabra",
)
_PREFERRED_MIC: str | None = None
_LAST_ACTIVE_MIC: str = "Windows Default Microphone"


class _WAVEINCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", wintypes.WORD),
        ("wPid", wintypes.WORD),
        ("vDriverVersion", wintypes.UINT),
        ("szPname", wintypes.WCHAR * 32),
        ("dwFormats", wintypes.DWORD),
        ("wChannels", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
    ]


class _WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class _WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_void_p),
        ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.DWORD),
        ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


def set_preferred_microphone(name: str | None) -> None:
    """Pin a specific mic name/index, or None/'auto' to always prefer plugged-in headsets."""
    global _PREFERRED_MIC
    clean = (name or "").strip()
    _PREFERRED_MIC = None if clean.lower() in ("", "auto", "default", "windows default microphone") else clean


def get_active_input_name() -> str:
    """Return the most recently resolved microphone name."""
    return _LAST_ACTIVE_MIC


def list_input_devices() -> list[dict[str, Any]]:
    """Enumerate live Windows waveIn capture devices (hot-plug aware)."""
    winmm = ctypes.windll.winmm
    count = winmm.waveInGetNumDevs()
    devices: list[dict[str, Any]] = []
    for idx in range(count):
        caps = _WAVEINCAPSW()
        if winmm.waveInGetDevCapsW(idx, ctypes.byref(caps), ctypes.sizeof(caps)) != 0:
            continue
        name = caps.szPname.strip() or f"Microphone {idx}"
        low = name.lower()
        is_virtual = any(w in low for w in _VIRTUAL_MIC_WORDS)
        is_headset = (not is_virtual) and any(w in low for w in _HEADSET_MIC_WORDS)
        devices.append(
            {
                "index": str(idx),
                "name": name,
                "channels": int(caps.wChannels),
                "is_virtual": is_virtual,
                "is_headset": is_headset,
            }
        )
    pref_idx, _ = select_preferred_input_device(_PREFERRED_MIC, _devices=devices)
    for d in devices:
        d["is_default"] = d["index"] == str(pref_idx)
    return devices


def select_preferred_input_device(
    preferred_name: str | None = None,
    _devices: list[dict[str, Any]] | None = None,
) -> tuple[int, str]:
    """Select plugged-in headset mic first, else explicit preference, else WAVE_MAPPER."""
    devices = _devices if _devices is not None else list_input_devices()
    pin = (preferred_name if preferred_name is not None else _PREFERRED_MIC) or ""
    pin_low = pin.strip().lower()
    if pin_low and pin_low not in ("auto", "default", "windows default microphone"):
        for d in devices:
            if d["index"] == pin.strip() or pin_low in d["name"].lower():
                return int(d["index"]), d["name"]

    for d in devices:
        if d["is_headset"] and not d["is_virtual"]:
            return int(d["index"]), d["name"]

    for d in devices:
        if not d["is_virtual"]:
            return WAVE_MAPPER, f"Windows Default ({d['name']})"

    return WAVE_MAPPER, "Windows Default Microphone"


def synthesize_speech_mp3(text: str, voice: str = DEFAULT_NEURAL_VOICE) -> bytes:
    """Synthesize natural neural speech as MP3 bytes using edge-tts."""
    import edge_tts

    clean = text.strip()
    if not clean:
        return b""

    async def _run() -> bytes:
        comm = edge_tts.Communicate(clean, voice)
        parts: list[bytes] = []
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                parts.append(chunk["data"])
        return b"".join(parts)

    return asyncio.run(_run())


def wav_rms(wav_bytes: bytes) -> float:
    """Compute RMS amplitude (0..32768) of a 16-bit PCM WAV buffer."""
    if len(wav_bytes) <= 44:
        return 0.0
    pcm = wav_bytes[44:]
    n = len(pcm) // 2
    if n <= 0:
        return 0.0
    samples = struct.unpack(f"<{n}h", pcm[: n * 2])
    mean_sq = sum(s * s for s in samples) / n
    return math.sqrt(mean_sq)


def _record_wavein_device(device_id: int, duration_sec: float) -> bytes:
    """Capture 16kHz 16-bit mono PCM WAV directly from a specific winmm waveIn device ID."""
    winmm = ctypes.windll.winmm
    wfx = _WAVEFORMATEX(1, 1, 16000, 32000, 2, 16, 0)
    hwi = ctypes.c_void_p()
    rc = winmm.waveInOpen(ctypes.byref(hwi), device_id, ctypes.byref(wfx), 0, 0, 0)
    if rc != 0:
        raise RuntimeError(f"waveInOpen failed (device={device_id}, code={rc})")

    dur = max(0.4, float(duration_sec))
    nbytes = int(16000 * 2 * dur)
    pcm_buf = (ctypes.c_char * nbytes)()
    hdr = _WAVEHDR()
    hdr.lpData = ctypes.addressof(pcm_buf)
    hdr.dwBufferLength = nbytes
    prepared = False
    try:
        rc = winmm.waveInPrepareHeader(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr))
        if rc != 0:
            raise RuntimeError(f"waveInPrepareHeader failed ({rc})")
        prepared = True
        rc = winmm.waveInAddBuffer(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr))
        if rc != 0:
            raise RuntimeError(f"waveInAddBuffer failed ({rc})")
        rc = winmm.waveInStart(hwi)
        if rc != 0:
            raise RuntimeError(f"waveInStart failed ({rc})")
        time.sleep(dur + 0.04)
        winmm.waveInStop(hwi)
        winmm.waveInReset(hwi)
        recorded = max(0, min(int(hdr.dwBytesRecorded), nbytes))
        bio = io.BytesIO()
        with wave.open(bio, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(bytes(pcm_buf[:recorded]))
        return bio.getvalue()
    finally:
        try:
            winmm.waveInReset(hwi)
        except Exception:
            pass
        if prepared:
            try:
                winmm.waveInUnprepareHeader(hwi, ctypes.byref(hdr), ctypes.sizeof(hdr))
            except Exception:
                pass
        try:
            winmm.waveInClose(hwi)
        except Exception:
            pass


def record_wav_winmm(duration_sec: float = 3.2, device_name: str | None = None) -> tuple[bytes, float]:
    """Record 16kHz 16-bit mono PCM WAV, auto-preferring plugged-in headset mics."""
    global _LAST_ACTIVE_MIC
    winmm = ctypes.windll.winmm
    if winmm.waveInGetNumDevs() == 0:
        raise RuntimeError("No Windows microphone input device detected.")

    dev_id, dev_name = select_preferred_input_device(device_name)
    _LAST_ACTIVE_MIC = dev_name
    try:
        wav_bytes = _record_wavein_device(dev_id, duration_sec)
    except Exception:
        if dev_id == WAVE_MAPPER:
            raise
        _LAST_ACTIVE_MIC = "Windows Default Microphone"
        wav_bytes = _record_wavein_device(WAVE_MAPPER, duration_sec)
    return wav_bytes, wav_rms(wav_bytes)


def transcribe_wav_bytes_wsl(wav_bytes: bytes, language: str = "en") -> str:
    """Transcribe 16kHz WAV bytes via the WSL2 Cactus Whistle service."""
    from mirage_wrapper import ensure_wsl_mirage_server

    base_url = ensure_wsl_mirage_server()
    b64 = base64.b64encode(wav_bytes).decode("ascii")
    req = urllib.request.Request(
        f"{base_url}/transcribe",
        data=json.dumps(
            {
                "audio_base64": b64,
                "language": language,
                "keywords": ["Ultron", "Mirage", "Steam", "Chrome", "Spotify", "Notepad", "Calculator", "Settings", "Terminal", "Code"],
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return str(data.get("text", "")).strip()


def speak(text: str) -> None:
    """Speak text aloud using pyttsx3."""
    try:
        import pyttsx3
    except ImportError as exc:
        raise RuntimeError("Install pyttsx3 for TTS: pip install pyttsx3") from exc

    engine = pyttsx3.init()
    engine.say(text)
    engine.runAndWait()


def listen(duration: float = 4.0) -> str:
    """Record from the Windows mic via winmm.dll and transcribe with WSL2 Whistle."""
    wav_bytes, rms = record_wav_winmm(duration_sec=duration)
    if rms < 120.0:
        return ""
    return transcribe_wav_bytes_wsl(wav_bytes)


def dictate_to_active_window(duration: float = 4.0) -> str:
    """Handy-style offline dictation: record mic, transcribe via WSL2 Whistle, and paste into the active window."""
    from handy_pill import get_handy_pill
    from tools import press_hotkey, set_clipboard

    pill = None
    try:
        pill = get_handy_pill()
        pill.show(f"Handy · Listening ({duration:.0f}s)...", mode="rec")
    except Exception:
        pill = None

    try:
        wav_bytes, rms = record_wav_winmm(duration_sec=duration)
        if rms < 110.0:
            if pill:
                pill.finish("No speech detected", mode="idle", auto_hide_ms=1200)
            return ""
        if pill:
            pill.update("Handy · Transcribing...", mode="proc")
        text = transcribe_wav_bytes_wsl(wav_bytes).strip()
        if not text:
            if pill:
                pill.finish("No speech recognized", mode="idle", auto_hide_ms=1200)
            return ""
        set_clipboard.invoke({"text": text})
        time.sleep(0.05)
        press_hotkey.invoke({"keys": "ctrl+v"})
        if pill:
            pill.finish(f"Pasted: {text}", mode="ok", auto_hide_ms=2000)
        return text
    except Exception as exc:
        if pill:
            pill.finish(f"Error: {exc}", mode="rec", auto_hide_ms=2200)
        raise


def start_global_hotkeys(on_command: Any, on_dictate: Any) -> Any:
    """Register system-wide Windows hotkeys: Ctrl+Alt+Space (command) and Ctrl+Alt+D (dictate)."""
    import threading
    from ctypes import wintypes

    MOD_ALT = 0x0001
    MOD_CONTROL = 0x0002
    MOD_NOREPEAT = 0x4000
    WM_HOTKEY = 0x0312
    VK_SPACE = 0x20
    VK_D = 0x44

    def _hotkey_loop() -> None:
        user32 = ctypes.windll.user32
        ok1 = user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_SPACE)
        ok2 = user32.RegisterHotKey(None, 2, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, VK_D)
        if not ok1 and not ok2:
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                if msg.wParam == 1 and on_command is not None:
                    threading.Thread(target=on_command, daemon=True).start()
                elif msg.wParam == 2 and on_dictate is not None:
                    threading.Thread(target=on_dictate, daemon=True).start()
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

    t = threading.Thread(target=_hotkey_loop, daemon=True, name="ultron-hotkeys")
    t.start()
    return t
