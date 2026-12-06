"""Bridge to the local debpalash/VoiceStudio backend (http://127.0.0.1:3900)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from langchain_core.tools import tool

VOICESTUDIO_DIR = Path(__file__).resolve().parent / "voicestudio"
VOICESTUDIO_WEB_SCRIPT = Path(__file__).resolve().parent / "voicestudio_web.py"
DEFAULT_VOICESTUDIO_URL = os.environ.get("VOICESTUDIO_URL", "http://127.0.0.1:3900")


def get_voicestudio_status(base_url: str = DEFAULT_VOICESTUDIO_URL, timeout: float = 1.5) -> dict[str, Any]:
    """Check whether the local VoiceStudio backend is reachable."""
    try:
        with urllib.request.urlopen(f"{base_url.rstrip('/')}/health", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return {"status": "ok", "url": base_url, "details": data}
    except Exception as exc:
        return {"status": "offline", "url": base_url, "error": str(exc)}


def ensure_voicestudio_server(base_url: str = DEFAULT_VOICESTUDIO_URL, timeout: float = 8.0) -> str:
    """Start the local VoiceStudio HTTP server if offline and wait until it responds."""
    url = base_url.rstrip("/")
    if get_voicestudio_status(url, timeout=1.0).get("status") == "ok":
        return url

    parsed = urllib.parse.urlparse(url)
    port = parsed.port or 3900
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    subprocess.Popen(
        [sys.executable, "-u", str(VOICESTUDIO_WEB_SCRIPT), "--no-browser", "--port", str(port)],
        cwd=str(VOICESTUDIO_WEB_SCRIPT.parent),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )
    deadline = time.time() + timeout
    while time.time() < deadline:
        if get_voicestudio_status(url, timeout=0.8).get("status") == "ok":
            return url
        time.sleep(0.25)
    raise RuntimeError(f"VoiceStudio server did not respond at {url} within {timeout}s")


def list_voicestudio_voices(base_url: str = DEFAULT_VOICESTUDIO_URL) -> list[dict[str, str]]:
    """Fetch available voices/profiles from VoiceStudio's OpenAI-compatible API."""
    url = base_url.rstrip("/")
    try:
        with urllib.request.urlopen(f"{url}/v1/audio/voices", timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        items = data.get("voices") or data.get("data") or []
        return [
            {
                "id": str(v.get("id") or v.get("voice_id") or v.get("name") or ""),
                "name": str(v.get("name") or v.get("id") or "Voice"),
            }
            for v in items
            if isinstance(v, dict) and (v.get("id") or v.get("name"))
        ]
    except Exception:
        return []


def synthesize_voicestudio_mp3(
    text: str,
    voice: str = "en-GB-RyanNeural",
    base_url: str = DEFAULT_VOICESTUDIO_URL,
) -> bytes:
    """Synthesize speech via VoiceStudio's local POST /v1/audio/speech endpoint."""
    url = ensure_voicestudio_server(base_url)
    payload = json.dumps(
        {
            "model": "tts-1",
            "input": text,
            "voice": voice,
            "response_format": "mp3",
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{url}/v1/audio/speech",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.read()


@tool
def voicestudio_status() -> str:
    """Check whether the cloned VoiceStudio local backend (127.0.0.1:3900) is running."""
    st = get_voicestudio_status()
    if st.get("status") == "ok":
        return f"VoiceStudio online at {st['url']}: {json.dumps(st.get('details', {}))}"
    return (
        f"VoiceStudio is offline at {st['url']}. "
        f"Repo is cloned at '{VOICESTUDIO_DIR}'. Start its backend or install via README to enable voice cloning."
    )


@tool
def voicestudio_list_voices() -> str:
    """List cloned and designed voices available in the local VoiceStudio server."""
    voices = list_voicestudio_voices()
    if not voices:
        return "No VoiceStudio voices returned (ensure VoiceStudio backend is running on 127.0.0.1:3900)."
    return "\n".join(f"- {v['name']} (id: {v['id']})" for v in voices)


VOICESTUDIO_TOOLS = [voicestudio_status, voicestudio_list_voices]
