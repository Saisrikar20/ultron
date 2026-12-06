"""Standalone VoiceStudio Web App serving the exact debpalash/VoiceStudio React frontend (http://127.0.0.1:3900)."""

from __future__ import annotations

import argparse
import asyncio
import base64
from datetime import datetime
import json
import mimetypes
import threading
import urllib.parse
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import edge_tts

from voice import record_wav_winmm, transcribe_wav_bytes_wsl

BASE_DIR = Path(__file__).resolve().parent
VS_DIST_DIR = BASE_DIR / "voicestudio" / "frontend" / "dist"
CLIPS_DIR = BASE_DIR / "workspace" / "voicestudio"
CLIPS_DIR.mkdir(parents=True, exist_ok=True)
GENS_PATH = CLIPS_DIR / "generations.json"

VOICES = [
    {"id": "en-GB-RyanNeural", "name": "Ryan (UK Jarvis)", "language": "en-GB", "gender": "male"},
    {"id": "en-GB-SoniaNeural", "name": "Sonia (UK)", "language": "en-GB", "gender": "female"},
    {"id": "en-US-AndrewMultilingualNeural", "name": "Andrew (US Neural)", "language": "en-US", "gender": "male"},
    {"id": "en-US-AriaNeural", "name": "Aria (US Neural)", "language": "en-US", "gender": "female"},
    {"id": "en-US-GuyNeural", "name": "Guy (US Studio)", "language": "en-US", "gender": "male"},
    {"id": "en-IN-PrabhatNeural", "name": "Prabhat (IN)", "language": "en-IN", "gender": "male"},
    {"id": "en-IN-NeerjaNeural", "name": "Neerja (IN)", "language": "en-IN", "gender": "female"},
    {"id": "de-DE-ConradNeural", "name": "Conrad (DE)", "language": "de-DE", "gender": "male"},
    {"id": "fr-FR-HenriNeural", "name": "Henri (FR)", "language": "fr-FR", "gender": "male"},
    {"id": "es-ES-AlvaroNeural", "name": "Alvaro (ES)", "language": "es-ES", "gender": "male"},
    {"id": "ja-JP-NanamiNeural", "name": "Nanami (JP)", "language": "ja-JP", "gender": "female"},
]

PROFILES = [
    {
        "id": v["id"],
        "name": v["name"],
        "description": f"Neural studio voice ({v['language']})",
        "language": v["language"].split("-")[0],
        "engine": "edge-neural",
        "created_at": "2026-12-06T00:00:00Z",
        "updated_at": "2026-12-06T00:00:00Z",
        "sample_count": 1,
        "locked": False,
    }
    for v in VOICES
]


def _read_gens() -> list[dict[str, Any]]:
    if not GENS_PATH.exists():
        return []
    try:
        data = json.loads(GENS_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_gen(text: str, voice_id: str, filename: str) -> dict[str, Any]:
    items = _read_gens()
    item = {
        "id": uuid.uuid4().hex[:12],
        "profile_id": voice_id,
        "text": text,
        "language": "en",
        "audio_path": f"/api/clip?name={filename}",
        "audio_url": f"/api/clip?name={filename}",
        "filename": filename,
        "duration": max(1.0, round(len(text.split()) / 2.5, 1)),
        "created_at": datetime.now().isoformat() + "Z",
        "engine": "edge-neural",
    }
    items.insert(0, item)
    GENS_PATH.write_text(json.dumps(items[:50], indent=2), encoding="utf-8")
    return item


def _synthesize_mp3(text: str, voice: str, rate: str = "+0%", pitch: str = "+0Hz") -> bytes:
    async def _run() -> bytes:
        comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
        parts = [c["data"] async for c in comm.stream() if c["type"] == "audio"]
        return b"".join(parts)

    return asyncio.run(_run())


def _normalize_api_path(path: str) -> str:
    if path.startswith("/api/") and not path.startswith(("/api/settings", "/api/auth", "/api/integrations", "/api/mcp", "/api/clip", "/api/clips", "/api/stt-mic")):
        return path[4:]
    return path


def start_voicestudio_server(host: str = "127.0.0.1", port: int = 3900, open_browser: bool = True) -> None:
    class VSHandler(BaseHTTPRequestHandler):
        def _json(self, code: int, data: Any) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "*")
            self.end_headers()

        def do_GET(self) -> None:
            raw_path = self.path.split("?", 1)[0]
            path = _normalize_api_path(raw_path)

            if path == "/health":
                self._json(200, {"status": "ok", "healthy": True, "ready": True, "app": "voicestudio", "version": "0.5.9-beta.12", "voices": len(VOICES)})
                return
            if path == "/setup/status":
                self._json(200, {"models_ready": True, "missing": [], "hf_cache_dir": str(CLIPS_DIR), "disk_free_gb": 180.0, "min_free_gb": 5.0, "enough_disk": True})
                return
            if path == "/setup/preflight":
                self._json(200, {"ok": True, "checks": [], "python": "3.14", "ffmpeg": True, "network": True, "disk_free_gb": 180.0})
                return
            if path == "/media-tools/status":
                self._json(200, {"ffmpeg": True, "ffprobe": True, "installed": True, "ready": True, "source": "system"})
                return
            if path == "/models":
                self._json(200, {"models": [{"repo_id": "edge-neural", "label": "Neural Studio TTS", "role": "TTS", "size_gb": 0.1, "required": False, "installed": True, "size_on_disk_bytes": 1000000, "nb_files": 1, "supported": True, "curated": True}], "total_installed_bytes": 1000000, "hf_cache_dir": str(CLIPS_DIR), "disk_free_gb": 180.0, "platform_tags": ["win32"]})
                return
            if path == "/models/install/status":
                self._json(200, {"jobs": [], "active": []})
                return
            if path == "/system/notifications":
                self._json(200, {"notifications": [], "unread": 0})
                return
            if path == "/api/settings/diagnostics":
                self._json(200, {"crash_reporting": False, "diagnostics": False})
                return
            if path == "/api/settings/analytics":
                self._json(200, {"enabled": False})
                return
            if path == "/audiobook/jobs":
                self._json(200, {"jobs": []})
                return
            if path == "/generate/budget":
                self._json(200, {"timeout_s": 300, "remaining_s": 300, "active": 0})
                return
            if path == "/engines/omnivoice-gguf/gpu-offer":
                self._json(200, {"available": False, "reason": "local"})
                return
            if path in ("/startup/progress",):
                self._json(200, {"ready": True, "stage": "ready", "progress": 100, "message": "Ready"})
                return
            if path in ("/sysinfo", "/system/info"):
                self._json(200, {"cpu": 18, "ram": 20, "total_ram": 32, "vram": 4, "gpu_active": False, "platform": "windows", "version": "0.5.9-beta.12"})
                return
            if path == "/model/status":
                self._json(200, {"loaded": True, "loading": False, "model": "edge-neural", "ready": True})
                return
            if path in ("/system/activity",):
                self._json(200, {"active": False, "tasks": []})
                return
            if path == "/v1/audio/voices":
                self._json(200, {"voices": VOICES})
                return
            if path == "/profiles":
                self._json(200, PROFILES)
                return
            if path == "/personalities":
                self._json(200, [])
                return
            if path == "/engines":
                self._json(
                    200,
                    {
                        "tts": {
                            "active": "edge-neural",
                            "active_model": "edge-neural",
                            "env_override": False,
                            "backends": [
                                {
                                    "id": "edge-neural",
                                    "name": "Neural Studio TTS",
                                    "label": "Neural Studio TTS",
                                    "installed": True,
                                    "available": True,
                                    "ready": True,
                                    "supports_cloning": False,
                                    "preset_voices": [v["id"] for v in VOICES],
                                    "default_voice": "en-GB-RyanNeural",
                                }
                            ],
                        },
                        "asr": {
                            "active": "faster-whisper",
                            "active_model": "whisper",
                            "env_override": False,
                            "backends": [
                                {
                                    "id": "faster-whisper",
                                    "name": "Faster Whisper (Local)",
                                    "label": "Faster Whisper",
                                    "installed": True,
                                    "available": True,
                                    "ready": True,
                                }
                            ],
                        },
                        "llm": {"active": "off", "active_model": None, "env_override": False, "backends": []},
                    },
                )
                return
            if path in ("/engines/tts", "/engines/status"):
                self._json(200, {"active": "edge-neural", "active_model": "edge-neural", "env_override": False, "backends": [{"id": "edge-neural", "name": "Neural Studio TTS", "label": "Neural Studio TTS", "installed": True, "available": True, "ready": True, "supports_cloning": False, "preset_voices": [v["id"] for v in VOICES], "default_voice": "en-GB-RyanNeural"}]})
                return
            if path == "/engines/asr":
                self._json(200, {"active": "faster-whisper", "active_model": "whisper", "env_override": False, "backends": [{"id": "faster-whisper", "name": "Faster Whisper (Local)", "label": "Faster Whisper", "installed": True, "available": True, "ready": True}]})
                return
            if path == "/engines/llm":
                self._json(200, {"active": "off", "active_model": None, "env_override": False, "backends": []})
                return
            if path == "/engines/diarisation":
                self._json(200, {"active": "pyannote", "label": "pyannote 3.1", "model": "pyannote/speaker-diarization-3.1", "installed": False, "loaded": False, "reason": None, "options": []})
                return
            if path == "/engines/translation":
                self._json(200, {"active": "argos", "engines": [], "sandboxed": False})
                return
            if path == "/engines/effects/presets":
                self._json(200, {"presets": []})
                return
            if path == "/dictation/models":
                self._json(200, {"models": [], "engine_available": True, "engine_reason": None, "default_model_id": "whisper"})
                return
            if path == "/dictation/prefs":
                self._json(200, {"enabled": True, "mode": "toggle", "model_id": "whisper", "prompt": ""})
                return
            if path == "/model/loaded":
                self._json(200, {"models": [{"id": "edge-neural", "label": "Neural Studio TTS", "loaded": True}], "count": 1})
                return
            if path == "/api/settings/performance-profile":
                self._json(
                    200,
                    {
                        "global": "balanced",
                        "overrides": {},
                        "effective": {"tts": "balanced", "asr": "balanced", "dictation": "balanced", "translation": "balanced"},
                        "tiers": ["fast", "balanced", "quality", "max"],
                        "global_choices": ["fast", "balanced", "quality", "max", "auto"],
                        "families": ["tts", "asr", "dictation", "translation"],
                        "implemented_families": ["tts", "asr"],
                        "applicable_families": ["tts", "asr"],
                        "tts_tiered_engines": [],
                        "targets": {},
                        "selections": {},
                        "plan": {"families": {}},
                        "downloads_started": False,
                    },
                )
                return
            if path == "/history":
                self._json(200, _read_gens())
                return
            if path == "/generations":
                items = _read_gens()
                self._json(200, {"items": items, "total": len(items)})
                return
            if path in ("/batch/jobs", "/export/history", "/stories", "/projects", "/archetypes/categories", "/exports"):
                self._json(200, [])
                return
            if path == "/api/settings":
                self._json(200, {"setup_completed": True, "onboarding_completed": True, "default_engine": "edge-neural", "theme": "dark"})
                return
            if path == "/api/clips":
                clips = sorted((p.name for p in CLIPS_DIR.glob("*.mp3")), reverse=True)
                self._json(200, {"clips": clips[:30]})
                return
            if path == "/api/clip":
                qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                name = Path((qs.get("name") or [""])[0]).name
                target = CLIPS_DIR / name
                if not target.is_file():
                    self.send_error(404)
                    return
                data = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            # Serve exact VoiceStudio built SPA static files
            rel = "index.html" if raw_path in ("/", "/index.html") else raw_path.lstrip("/")
            target = (VS_DIST_DIR / rel).resolve()
            if not target.is_file() or VS_DIST_DIR not in target.parents:
                target = VS_DIST_DIR / "index.html"
            raw = target.read_bytes()
            if target.name == "early-error-capture.js":
                raw = (b"try{localStorage.setItem('voicestudio.setup.complete.v1','1');}catch{}\n" + raw)
            ctype, _ = mimetypes.guess_type(str(target))
            self.send_response(200)
            self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8" if (ctype or "").startswith("text/") else (ctype or "application/octet-stream"))
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:
            raw_path = self.path.split("?", 1)[0]
            path = _normalize_api_path(raw_path)
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                payload = {}

            if path in ("/v1/audio/speech", "/tts/stream"):
                try:
                    text = str(payload.get("input") or payload.get("text") or "").strip()
                    voice_id = str(payload.get("voice") or payload.get("profile_id") or "en-GB-RyanNeural")
                    if voice_id in {"alloy", "echo", "fable", "onyx", "nova", "shimmer"}:
                        voice_id = "en-GB-RyanNeural"
                    rate = str(payload.get("rate") or "+0%")
                    pitch = str(payload.get("pitch") or "+0Hz")
                    mp3 = _synthesize_mp3(text, voice=voice_id, rate=rate, pitch=pitch)
                    if payload.get("save"):
                        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                        fname = f"clip_{stamp}.mp3"
                        (CLIPS_DIR / fname).write_bytes(mp3)
                        _save_gen(text, voice_id, fname)
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/mpeg")
                    self.send_header("Content-Length", str(len(mp3)))
                    self.end_headers()
                    self.wfile.write(mp3)
                except Exception as exc:
                    self._json(500, {"error": str(exc)})
                return

            if path == "/generate":
                try:
                    text = str(payload.get("text") or payload.get("input") or "").strip()
                    voice_id = str(payload.get("profile_id") or payload.get("voice") or "en-GB-RyanNeural")
                    mp3 = _synthesize_mp3(text, voice=voice_id)
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    fname = f"clip_{stamp}.mp3"
                    (CLIPS_DIR / fname).write_bytes(mp3)
                    item = _save_gen(text, voice_id, fname)
                    self._json(200, item)
                except Exception as exc:
                    self._json(500, {"error": str(exc)})
                return

            if path == "/api/stt-mic":
                try:
                    wav, rms = record_wav_winmm(duration_sec=5.0)
                    text = transcribe_wav_bytes_wsl(wav) if rms >= 90.0 else ""
                    self._json(200, {"ok": True, "text": text})
                except Exception as exc:
                    self._json(500, {"ok": False, "error": str(exc)})
                return

            if path == "/v1/audio/transcriptions":
                try:
                    b64 = str(payload.get("audio_base64", ""))
                    if not b64:
                        self._json(400, {"error": "Missing audio_base64"})
                        return
                    text = transcribe_wav_bytes_wsl(base64.b64decode(b64))
                    self._json(200, {"text": text})
                except Exception as exc:
                    self._json(500, {"error": str(exc)})
                return

            self._json(200, {"ok": True})

        def log_message(self, format: str, *args: Any) -> None:
            return

    class _Server(ThreadingHTTPServer):
        allow_reuse_address = False

    server = _Server((host, port), VSHandler)
    url = f"http://{host}:{port}"
    print(f"VoiceStudio Official Web UI online at {url}", flush=True)
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Standalone VoiceStudio Official Web App")
    parser.add_argument("--port", type=int, default=3900)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    start_voicestudio_server(port=args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    main()
