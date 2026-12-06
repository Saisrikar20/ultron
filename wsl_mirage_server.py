"""HTTP server running Cactus-Compute Mirage inside WSL2 Ubuntu."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import cactus

DEFAULT_WSL_WEIGHTS = "/mnt/g/data divergence ml/eval_workspace/mirage/mirage.cact"
_MODEL_LOCK = threading.Lock()
_MODEL: cactus.Mirage | None = None
_WHISTLE: cactus.Whistle | None = None
_WEIGHTS_PATH: str | None = None


def to_wsl_path(path_str: str) -> str:
    """Convert a Windows path (e.g. G:\\ai agent\\a.png) to WSL /mnt/g/... if needed."""
    match = re.match(r"^([A-Za-z]):[\\/](.*)$", path_str.strip())
    if match:
        drive = match.group(1).lower()
        rest = match.group(2).replace("\\", "/")
        return f"/mnt/{drive}/{rest}"
    return path_str


def resolve_weights(weights: str | None = None) -> str | None:
    """Resolve Mirage weights path in WSL."""
    if weights:
        candidate = to_wsl_path(weights)
        if Path(candidate).exists():
            return candidate
    env_w = os.environ.get("MIRAGE_WEIGHTS")
    if env_w:
        candidate = to_wsl_path(env_w)
        if Path(candidate).exists():
            return candidate
    if Path(DEFAULT_WSL_WEIGHTS).exists():
        return DEFAULT_WSL_WEIGHTS
    return None


def get_model(weights: str | None = None) -> cactus.Mirage:
    """Lazily initialize and cache the Mirage model."""
    global _MODEL, _WEIGHTS_PATH
    resolved = resolve_weights(weights)
    with _MODEL_LOCK:
        if _MODEL is None or (resolved and resolved != _WEIGHTS_PATH):
            _WEIGHTS_PATH = resolved
            _MODEL = cactus.Mirage(weights=resolved)
        return _MODEL


def get_whistle() -> cactus.Whistle:
    """Lazily initialize and cache the Cactus Whistle STT model."""
    global _WHISTLE
    with _MODEL_LOCK:
        if _WHISTLE is None:
            _WHISTLE = cactus.Whistle()
        return _WHISTLE


def _compact_result(result: dict[str, Any], include_masks: bool = False) -> dict[str, Any]:
    """Strip large polygon mask arrays unless requested so LLM context stays lean."""
    if include_masks or not isinstance(result, dict):
        return result
    cleaned = dict(result)
    if isinstance(cleaned.get("objects"), list):
        cleaned["objects"] = [
            {k: v for k, v in obj.items() if k != "mask"} if isinstance(obj, dict) else obj
            for obj in cleaned["objects"]
        ]
    return cleaned


def _resolve_image_input(payload: dict[str, Any]) -> tuple[str, Path | None]:
    """Return an image path in WSL and an optional temp file path to clean up."""
    image_b64 = payload.get("image_base64")
    if image_b64:
        raw = base64.b64decode(image_b64)
        tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp.write(raw)
        tmp.close()
        return tmp.name, Path(tmp.name)

    image_path = payload.get("image_path") or payload.get("image")
    if not image_path:
        raise ValueError("Missing 'image_path' or 'image_base64'.")
    wsl_path = to_wsl_path(str(image_path))
    if not Path(wsl_path).exists():
        raise FileNotFoundError(f"Image not found in WSL: {wsl_path}")
    return wsl_path, None


def make_handler() -> type[BaseHTTPRequestHandler]:
    class MirageHandler(BaseHTTPRequestHandler):
        def _send_json(self, code: int, data: dict[str, Any]) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "model": "mirage",
                        "weights": _WEIGHTS_PATH or resolve_weights(),
                        "loaded": _MODEL is not None,
                    },
                )
                return
            self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:
            if self.path not in ("/describe", "/extract", "/search", "/transcribe"):
                self._send_json(404, {"error": "Not found"})
                return

            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            tmp_file: Path | None = None
            try:
                payload = json.loads(raw.decode("utf-8"))
                if self.path == "/transcribe":
                    audio_b64 = payload.get("audio_base64")
                    if not audio_b64:
                        raise ValueError("Missing 'audio_base64'.")
                    wav_bytes = base64.b64decode(audio_b64)
                    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
                    tmp.write(wav_bytes)
                    tmp.close()
                    tmp_file = Path(tmp.name)
                    whistle = get_whistle()
                    with _MODEL_LOCK:
                        res = whistle.transcribe(
                            tmp.name,
                            language=payload.get("language") or "en",
                            keywords=payload.get("keywords") or ["Ultron", "Mirage"],
                        )
                    self._send_json(200, {"ok": True, "text": str(res.get("text", "")).strip(), "raw": res})
                    return

                if self.path == "/search":
                    from ddgs import DDGS

                    query = str(payload.get("query", "")).strip()
                    max_results = int(payload.get("max_results", 5))
                    results = list(DDGS().text(query, max_results=max_results)) if query else []
                    self._send_json(200, {"ok": True, "results": results})
                    return

                img_path, tmp_file = _resolve_image_input(payload)
                model = get_model(payload.get("weights"))

                with _MODEL_LOCK:
                    if self.path == "/describe":
                        res = model.describe(
                            img_path,
                            options=payload.get("options"),
                            language=payload.get("language"),
                            keywords=payload.get("keywords"),
                        )
                        res = _compact_result(res, include_masks=bool(payload.get("include_masks", False)))
                    else:
                        form = payload.get("form")
                        if not isinstance(form, dict) or not form:
                            raise ValueError("'form' must be a non-empty dictionary.")
                        res = model.extract(img_path, form, **(payload.get("options") or {}))
                        res = _compact_result(res, include_masks=bool(payload.get("include_masks", False)))

                self._send_json(200, {"ok": True, "result": res})
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
            finally:
                if tmp_file is not None:
                    tmp_file.unlink(missing_ok=True)

        def log_message(self, format: str, *args: Any) -> None:
            return

    return MirageHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="WSL Mirage Vision HTTP Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--weights", default=None)
    parser.add_argument("--preload", action="store_true", help="Preload Mirage model on startup")
    args = parser.parse_args()

    if args.preload:
        get_model(args.weights)

    server = ThreadingHTTPServer((args.host, args.port), make_handler())
    print(f"Mirage WSL server listening on http://{args.host}:{args.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
