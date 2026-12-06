"""Standalone Handy Web & Desktop App serving the exact cjpais/Handy React frontend (http://127.0.0.1:8769)."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import mimetypes
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from tools import press_hotkey, set_clipboard
from voice import record_wav_winmm, start_global_hotkeys, transcribe_wav_bytes_wsl

BASE_DIR = Path(__file__).resolve().parent
HANDY_DIST_DIR = BASE_DIR / "handy" / "dist"
WORKSPACE_DIR = BASE_DIR / "workspace"
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
HISTORY_PATH = WORKSPACE_DIR / "handy_history.json"
SETTINGS_PATH = WORKSPACE_DIR / "handy_settings.json"

DEFAULT_HANDY_SETTINGS: dict[str, Any] = {
    "settings_schema_version": 1,
    "onboarding_completed": True,
    "bindings": {
        "transcribe": {
            "id": "transcribe",
            "name": "Transcribe",
            "description": "Start or stop offline voice dictation",
            "default_binding": "Ctrl+Alt+D",
            "current_binding": "Ctrl+Alt+D",
        }
    },
    "shortcut_activation": "toggle",
    "hold_threshold_ms": 250,
    "audio_feedback": True,
    "audio_feedback_volume": 0.6,
    "sound_theme": "marimba",
    "start_hidden": False,
    "autostart_enabled": False,
    "update_checks_enabled": False,
    "selected_model": "cactus-whistle-wsl2",
    "always_on_microphone": False,
    "selected_microphone": "auto",
    "clamshell_microphone": None,
    "selected_output_device": "Default Output",
    "translate_to_english": False,
    "selected_language": "en",
    "spoken_languages": ["en"],
    "language_detection": "off",
    "language_detection_window_sec": 3,
    "overlay_position": "bottom",
    "overlay_style": "pill",
    "debug_mode": False,
    "custom_words": ["Ultron", "Mirage", "VoiceStudio"],
    "model_unload_timeout": "never",
    "word_correction_threshold": 0.18,
    "history_limit": 50,
    "recording_retention_period": "preserve_limit",
    "paste_method": "ctrl_v",
    "clipboard_handling": "copy_to_clipboard",
    "auto_submit": False,
    "auto_submit_key": "enter",
    "post_process_enabled": False,
    "post_process_provider_id": "ollama",
    "post_process_providers": [
        {
            "id": "ollama",
            "label": "Ollama (Local)",
            "base_url": "http://127.0.0.1:11434/v1",
            "allow_base_url_edit": True,
            "models_endpoint": "/models",
            "supports_structured_output": False,
            "supports_reasoning": False,
        }
    ],
    "post_process_api_keys": {"ollama": ""},
    "post_process_models": {"ollama": "hermes3:8b"},
    "post_process_prompts": [
        {
            "id": "default_improve_transcriptions",
            "name": "Clean Dictation",
            "prompt": "Fix punctuation, capitalization, and obvious speech-to-text typos. Return ONLY the cleaned text.",
        }
    ],
    "post_process_selected_prompt_id": "default_improve_transcriptions",
    "mute_while_recording": False,
    "append_trailing_space": True,
    "app_language": "en",
    "experimental_enabled": False,
    "show_tray_icon": True,
    "paste_delay_ms": 50,
    "paste_delay_after_ms": 50,
    "reliable_paste": False,
    "typing_tool": "enigo",
    "external_script_path": None,
    "filler_word_removal_enabled": False,
    "vad_enabled": True,
    "vad_backend": "silero",
    "lazy_stream_close": False,
    "airpods_mode": False,
    "extra_recording_buffer_ms": 150,
    "long_form_chunking": False,
    "chinese_script": "as_transcribed",
    "whats_new_last_seen_version": "0.10.2",
    "show_whats_new_on_update": False,
}

HANDY_MODELS = [
    {
        "id": "cactus-whistle-wsl2",
        "name": "Cactus Whistle (WSL2 Local)",
        "description": "Local offline multilingual STT running via WSL2 Cactus Whistle (:8766).",
        "filename": "whistle.cact",
        "source": {"Url": {"url": "http://127.0.0.1:8766/transcribe", "sha256": None}},
        "size_mb": 42,
        "is_downloaded": True,
        "is_downloading": False,
        "partial_size": 0,
        "accuracy_score": 0.92,
        "speed_score": 0.98,
        "supports_translation": False,
        "is_recommended": True,
        "supported_languages": ["en", "de", "fr", "es", "it", "nl", "pl"],
        "supports_language_selection": True,
        "is_custom": False,
        "supports_streaming": True,
        "supports_language_detection": True,
    }
]

TAURI_SHIM_JS = r"""
(() => {
  const callbacks = new Map();
  let nextCbId = 1;

  window.__TAURI_OS_PLUGIN_INTERNALS__ = {
    osType: "windows",
    platform: "windows",
    family: "windows",
    arch: "x86_64",
    version: "11",
    exeExtension: ".exe",
    eol: "\r\n",
    locale: "en-US",
  };

  window.__TAURI_EVENT_PLUGIN_INTERNALS__ = {
    unregisterListener() {},
  };

  window.__TAURI_INTERNALS__ = {
    metadata: {
      currentWindow: { label: "main" },
      currentWebview: { label: "main", windowLabel: "main" },
    },
    transformCallback(callback, once = false) {
      const id = nextCbId++;
      callbacks.set(id, (data) => {
        if (once) callbacks.delete(id);
        if (typeof callback === "function") callback(data);
      });
      return id;
    },
    unregisterCallback(id) {
      callbacks.delete(id);
    },
    convertFileSrc(filePath, protocol = "asset") {
      return `/api/file?path=${encodeURIComponent(filePath || "")}`;
    },
    async invoke(cmd, args = {}) {
      if (cmd === "plugin:event|listen") return nextCbId++;
      if (cmd === "plugin:event|unlisten" || cmd === "plugin:event|emit") return null;
      if (cmd === "plugin:os|locale") return "en-US";
      if (cmd === "plugin:os|platform" || cmd === "plugin:os|os_type") return "windows";
      if (cmd.startsWith("plugin:window|") || cmd.startsWith("plugin:webview|")) return null;
      const res = await fetch("/api/tauri", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ cmd, args }),
      });
      const payload = await res.json();
      if (!res.ok) throw new Error(payload.error || "Tauri command failed");
      return payload.result;
    },
  };

  // Floating quick dictation trigger inside Handy Web UI
  window.addEventListener("DOMContentLoaded", () => {
    const bar = document.createElement("div");
    bar.style.cssText = "position:fixed;bottom:44px;right:18px;z-index:9999;display:flex;gap:8px;align-items:center;background:#111827;border:1px solid #374151;padding:8px 12px;border-radius:999px;box-shadow:0 10px 25px rgba(0,0,0,0.45);font-family:system-ui,sans-serif;font-size:12px;color:#f3f4f6;";
    const btn = document.createElement("button");
    btn.textContent = "Record & Transcribe (5s)";
    btn.style.cssText = "background:#ec4899;color:#fff;border:none;padding:6px 12px;border-radius:999px;font-weight:600;cursor:pointer;";
    const st = document.createElement("span");
    st.textContent = "Hotkey: Ctrl+Alt+D";
    st.style.color = "#9ca3af";
    btn.onclick = async () => {
      btn.disabled = true;
      btn.textContent = "Listening 5s...";
      st.textContent = "Speak now";
      try {
        const r = await fetch("/api/dictate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ duration: 5.0, polish: false, auto_paste: true }),
        });
        const d = await r.json();
        st.textContent = d.text ? `Transcribed: ${d.text.slice(0, 36)}` : "No speech detected";
      } catch (e) {
        st.textContent = "Error: " + e.message;
      } finally {
        btn.disabled = false;
        btn.textContent = "Record & Transcribe (5s)";
      }
    };
    bar.appendChild(btn);
    bar.appendChild(st);
    document.body.appendChild(bar);
  });
})();
"""


def _read_settings() -> dict[str, Any]:
    merged = json.loads(json.dumps(DEFAULT_HANDY_SETTINGS))
    if SETTINGS_PATH.exists():
        try:
            saved = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                merged.update(saved)
        except Exception:
            pass
    return merged


def _write_settings(settings: dict[str, Any]) -> None:
    SETTINGS_PATH.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def _read_history() -> list[dict[str, Any]]:
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _append_history(text: str) -> None:
    items = _read_history()
    ts = int(time.time())
    items.insert(
        0,
        {
            "id": ts,
            "file_name": f"handy_{ts}.wav",
            "timestamp": ts,
            "saved": False,
            "title": datetime.now().strftime("%b %d · %H:%M"),
            "transcription_text": text,
            "post_processed_text": None,
            "post_process_prompt": None,
            "post_process_requested": False,
            "source_name": None,
            "language": "en",
            "language_source": "manual",
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "text": text,
        },
    )
    HISTORY_PATH.write_text(json.dumps(items[:50], indent=2), encoding="utf-8")


def _cleanup_with_ollama(text: str) -> str:
    try:
        import ollama

        resp = ollama.chat(
            model="hermes3:8b",
            messages=[
                {
                    "role": "system",
                    "content": "Fix punctuation, capitalization, and obvious speech-to-text typos. Return ONLY the cleaned text.",
                },
                {"role": "user", "content": text},
            ],
        )
        cleaned = (resp["message"]["content"] if isinstance(resp, dict) else resp.message.content).strip()
        return cleaned or text
    except Exception:
        return text


def run_handy_dictation(duration: float = 5.0, polish: bool = False, auto_paste: bool = True) -> str:
    from handy_pill import get_handy_pill

    pill = None
    try:
        pill = get_handy_pill()
        pill.show(f"Handy · Listening ({duration:.0f}s)...", mode="rec")
    except Exception:
        pill = None

    try:
        wav_bytes, rms = record_wav_winmm(duration_sec=duration)
        if rms < 90.0:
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
        if polish:
            if pill:
                pill.update("Handy · Polishing text...", mode="proc")
            text = _cleanup_with_ollama(text)
        _append_history(text)
        set_clipboard.invoke({"text": text})
        if auto_paste:
            time.sleep(0.05)
            press_hotkey.invoke({"keys": "ctrl+v"})
        if pill:
            pill.finish(f"{'Pasted' if auto_paste else 'Copied'}: {text}", mode="ok", auto_hide_ms=2000)
        return text
    except Exception as exc:
        if pill:
            pill.finish(f"Error: {exc}", mode="rec", auto_hide_ms=2200)
        raise


def _handle_tauri_command(cmd: str, args: dict[str, Any]) -> Any:
    settings = _read_settings()
    if cmd in ("get_app_settings", "get_default_settings"):
        return settings
    if cmd == "get_available_models":
        return HANDY_MODELS
    if cmd == "get_current_model":
        return settings.get("selected_model", "cactus-whistle-wsl2")
    if cmd in ("get_retired_models", "get_active_notices"):
        return []
    if cmd == "get_available_microphones":
        from voice import list_input_devices

        devs = list_input_devices()
        selected = str(settings.get("selected_microphone") or "auto")
        is_auto = selected.lower() in ("auto", "default", "windows default microphone", "")
        return [
            {"index": "auto", "name": "Auto (Prefer Plugged-in Headset)", "is_default": is_auto},
            *[
                {
                    "index": d["index"],
                    "name": d["name"],
                    "is_default": d["name"] == selected or d["index"] == selected,
                }
                for d in devs
            ],
        ]
    if cmd == "get_available_output_devices":
        return [{"index": "0", "name": "Default Output", "is_default": True}]
    if cmd == "get_history_entries":
        return _read_history()
    if cmd == "get_secure_input_status":
        return {"secure_input_active": False, "active_app": None}
    if cmd == "is_update_checks_locked":
        return True
    if cmd == "is_language_detector_downloaded":
        return True
    if cmd == "check_custom_sounds":
        return {"start": False, "stop": False}
    if cmd == "get_available_accelerators":
        return {"transcribe": ["cpu", "wsl2"], "gpu_devices": []}
    if cmd in ("set_active_model",):
        settings["selected_model"] = args.get("modelId") or args.get("model_id") or "cactus-whistle-wsl2"
        _write_settings(settings)
        return None
    if cmd.startswith("change_") and cmd.endswith("_setting"):
        key = cmd[len("change_") : -len("_setting")]
        if args:
            val = next(iter(args.values()))
            settings[key] = val
            _write_settings(settings)
            if key == "selected_microphone":
                from voice import set_preferred_microphone

                set_preferred_microphone(str(val))
        return None
    if cmd in ("set_selected_microphone", "select_microphone"):
        val = args.get("deviceName") or args.get("microphone") or args.get("name") or "auto"
        settings["selected_microphone"] = val
        _write_settings(settings)
        from voice import set_preferred_microphone

        set_preferred_microphone(str(val))
        return None
    if cmd == "toggle_history_entry_saved":
        items = _read_history()
        eid = args.get("id")
        for it in items:
            if it.get("id") == eid:
                it["saved"] = not bool(it.get("saved"))
        HISTORY_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")
        return None
    if cmd == "delete_history_entry":
        eid = args.get("id")
        items = [it for it in _read_history() if it.get("id") != eid]
        HISTORY_PATH.write_text(json.dumps(items, indent=2), encoding="utf-8")
        return None
    if cmd == "fetch_post_process_models":
        return ["hermes3:8b", "qwen2.5-coder:14b", "gemma4:latest"]
    return None


def start_handy_server(host: str = "127.0.0.1", port: int = 8769, open_browser: bool = True, hotkeys: bool = True) -> None:
    if hotkeys:
        start_global_hotkeys(None, lambda: run_handy_dictation(duration=5.0, polish=False, auto_paste=True))

    class HandyHandler(BaseHTTPRequestHandler):
        def _json(self, code: int, data: dict[str, Any]) -> None:
            body = json.dumps(data).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/tauri-shim.js":
                data = TAURI_SHIM_JS.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/history":
                self._json(200, {"items": _read_history()})
                return
            if path == "/health":
                self._json(200, {"status": "ok", "app": "handy", "official_ui": HANDY_DIST_DIR.exists()})
                return

            rel = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
            target = (HANDY_DIST_DIR / rel).resolve()
            if not target.is_file() or HANDY_DIST_DIR not in target.parents:
                target = HANDY_DIST_DIR / "index.html"
            raw = target.read_bytes()
            if target.name == "index.html":
                html = raw.decode("utf-8").replace("</head>", '<script src="/tauri-shim.js"></script></head>')
                raw = html.encode("utf-8")
            ctype, _ = mimetypes.guess_type(str(target))
            self.send_response(200)
            self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8" if (ctype or "").startswith("text/") else (ctype or "application/octet-stream"))
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8"))
            except Exception:
                payload = {}

            if self.path == "/api/tauri":
                try:
                    res = _handle_tauri_command(str(payload.get("cmd", "")), payload.get("args") or {})
                    self._json(200, {"ok": True, "result": res})
                except Exception as exc:
                    self._json(500, {"ok": False, "error": str(exc)})
                return

            if self.path == "/api/dictate":
                try:
                    text = run_handy_dictation(
                        duration=float(payload.get("duration", 5.0)),
                        polish=bool(payload.get("polish", False)),
                        auto_paste=bool(payload.get("auto_paste", True)),
                    )
                    self._json(200, {"ok": True, "text": text})
                except Exception as exc:
                    self._json(500, {"ok": False, "error": str(exc)})
                return

            self.send_error(404)

        def log_message(self, format: str, *args: Any) -> None:
            return

    class _Server(ThreadingHTTPServer):
        allow_reuse_address = False

    server = _Server((host, port), HandyHandler)
    url = f"http://{host}:{port}"
    print(f"Handy Official Web UI online at {url}", flush=True)
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Standalone Handy Official Web App")
    parser.add_argument("--port", type=int, default=8769)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--no-hotkeys", action="store_true")
    args = parser.parse_args()
    start_handy_server(port=args.port, open_browser=not args.no_browser, hotkeys=not args.no_hotkeys)


if __name__ == "__main__":
    main()
