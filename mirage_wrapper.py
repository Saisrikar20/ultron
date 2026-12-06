"""Python wrapper for the Cactus-Compute Mirage vision model (with WSL2 HTTP service)."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from langchain_core.tools import tool

DEFAULT_LOCAL_WEIGHTS = Path(r"G:\data divergence ml\eval_workspace\mirage\mirage.cact")
WORKSPACE_DIR = Path(__file__).resolve().parent / "workspace"
WSL_SERVER_SCRIPT = Path(__file__).resolve().parent / "wsl_mirage_server.py"
DEFAULT_WSL_PORT = int(os.environ.get("MIRAGE_WSL_PORT", "8766"))
DEFAULT_WSL_URL = os.environ.get("MIRAGE_WSL_URL", f"http://127.0.0.1:{DEFAULT_WSL_PORT}")

_wsl_proc: subprocess.Popen[bytes] | None = None


def resolve_weights_path(weights: str | Path | None = None) -> str | None:
    """Resolve Mirage weights path from argument, env var, or local download."""
    if weights is not None:
        return str(weights)
    env_weights = os.environ.get("MIRAGE_WEIGHTS")
    if env_weights:
        return env_weights
    if DEFAULT_LOCAL_WEIGHTS.exists():
        return str(DEFAULT_LOCAL_WEIGHTS)
    return None


def resolve_image_path(image: str | Path) -> Path:
    """Resolve image path directly or relative to the agent workspace."""
    p = Path(image)
    if p.exists():
        return p.resolve()
    ws_candidate = WORKSPACE_DIR / image
    if ws_candidate.exists():
        return ws_candidate.resolve()
    return p


def _to_wsl_path(win_path: str | Path) -> str:
    """Convert a Windows path like G:\\ai agent\\img.png to /mnt/g/ai agent/img.png."""
    p = Path(win_path).resolve()
    drive = p.drive.rstrip(":").lower()
    rest = p.as_posix().split(":", 1)[-1].lstrip("/")
    return f"/mnt/{drive}/{rest}"


def get_mirage_status(base_url: str = DEFAULT_WSL_URL, timeout: float = 1.5) -> dict[str, Any]:
    """Return health status of the WSL Mirage HTTP server."""
    try:
        with urllib.request.urlopen(f"{base_url}/health", timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            data["url"] = base_url
            return data
    except Exception as exc:
        return {"status": "offline", "url": base_url, "error": str(exc)}


def ensure_wsl_mirage_server(
    port: int = DEFAULT_WSL_PORT,
    distro: str = "Ubuntu",
    startup_timeout: float = 20.0,
) -> str:
    """Ensure the Mirage HTTP server is running in WSL2 and return its base URL."""
    global _wsl_proc
    base_url = f"http://127.0.0.1:{port}"
    health = get_mirage_status(base_url, timeout=1.0)
    if health.get("status") == "ok":
        return base_url

    wsl_script = _to_wsl_path(WSL_SERVER_SCRIPT)
    cmd = [
        "wsl",
        "-d",
        distro,
        "--",
        "bash",
        "-lc",
        f'~/.venvs/mirage/bin/python "{wsl_script}" --port {port} --preload',
    ]
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    _wsl_proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creationflags,
    )

    deadline = time.monotonic() + startup_timeout
    while time.monotonic() < deadline:
        if get_mirage_status(base_url, timeout=1.0).get("status") == "ok":
            return base_url
        if _wsl_proc.poll() is not None:
            raise RuntimeError(f"WSL Mirage server exited prematurely with code {_wsl_proc.returncode}.")
        time.sleep(0.4)

    raise RuntimeError(f"Timed out waiting for WSL Mirage server on {base_url}.")


def _post_wsl_mirage(endpoint: str, payload: dict[str, Any], base_url: str | None = None) -> dict[str, Any]:
    """Send a JSON request to the WSL Mirage HTTP server."""
    url = (base_url or ensure_wsl_mirage_server()).rstrip("/") + endpoint
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            parsed = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Mirage HTTP {exc.code}: {body}") from exc

    if not parsed.get("ok"):
        raise RuntimeError(parsed.get("error", "Unknown Mirage server error"))
    return parsed["result"]


class MirageWrapper:
    """Wrapper around Cactus-Compute Mirage using local native lib or WSL2 HTTP service."""

    def __init__(
        self,
        weights: str | Path | None = None,
        buffer_size: int = 16_777_216,
        use_wsl: bool | None = None,
    ) -> None:
        self.weights = resolve_weights_path(weights)
        self.buffer_size = buffer_size
        self._model = None
        self._use_wsl = use_wsl

        if use_wsl is not True:
            try:
                import cactus

                self._model = cactus.Mirage(weights=self.weights, buffer_size=buffer_size)
                self._use_wsl = False
            except Exception as exc:
                if use_wsl is False:
                    raise
                if "4551" in str(exc) or "Application Control" in str(exc) or os.name == "nt":
                    self._use_wsl = True
                else:
                    raise

    def describe(
        self,
        image: str | Path,
        *,
        options: dict[str, Any] | None = None,
        language: str | None = None,
        keywords: list[str] | None = None,
        width: int | None = None,
        height: int | None = None,
        include_masks: bool = False,
        **settings: Any,
    ) -> Any:
        """Describe an image (scene, objects, OCR, spatial relations)."""
        img_path = resolve_image_path(image)
        if not img_path.exists():
            raise FileNotFoundError(f"Image not found: {image}")

        if self._use_wsl or self._model is None:
            merged = dict(options or {})
            merged.update(settings)
            return _post_wsl_mirage(
                "/describe",
                {
                    "image_path": str(img_path),
                    "weights": self.weights,
                    "language": language,
                    "keywords": keywords,
                    "options": merged or None,
                    "include_masks": include_masks,
                },
            )

        return self._model.describe(
            str(img_path),
            options=options,
            language=language,
            keywords=keywords,
            width=width,
            height=height,
            **settings,
        )

    def extract(
        self,
        image: str | Path,
        form: dict[str, Any],
        **options: Any,
    ) -> Any:
        """Extract structured data from an image matching ``form``."""
        img_path = resolve_image_path(image)
        if not img_path.exists():
            raise FileNotFoundError(f"Image not found: {image}")

        if self._use_wsl or self._model is None:
            return _post_wsl_mirage(
                "/extract",
                {
                    "image_path": str(img_path),
                    "weights": self.weights,
                    "form": form,
                    "options": options or None,
                },
            )

        return self._model.extract(str(img_path), form, **options)


_default_mirage: MirageWrapper | None = None


def _get_mirage() -> MirageWrapper:
    global _default_mirage
    if _default_mirage is None:
        _default_mirage = MirageWrapper()
    return _default_mirage


def _format_mirage_summary(res: dict[str, Any]) -> str:
    """Format Mirage JSON output into a concise, LLM-friendly report."""
    parts: list[str] = []
    if res.get("scene"):
        parts.append(f"Scene: {json.dumps(res['scene'])}")
    if res.get("reasoning"):
        parts.append(f"Summary: {res['reasoning']}")
    text_items = [t.get("string", "").strip() for t in res.get("text", []) if isinstance(t, dict) and t.get("string")]
    if text_items:
        parts.append("Detected text: " + " | ".join(text_items[:25]))
    objs = res.get("objects", [])
    if objs:
        obj_names = [f"{o.get('name')} ({o.get('position', '')})".strip() for o in objs[:20] if isinstance(o, dict)]
        parts.append("Objects: " + ", ".join(obj_names))
    return "\n".join(parts) if parts else json.dumps(res)


@tool
def mirage_describe_image(image_path: str, language: str | None = None) -> str:
    """Describe an image (scene, objects, OCR text) using the local Mirage vision model via WSL2."""
    try:
        result = _get_mirage().describe(image_path, language=language)
        if isinstance(result, dict):
            return _format_mirage_summary(result)
        return str(result)
    except Exception as exc:
        return f"Error running Mirage on '{image_path}': {exc}"


@tool
def mirage_extract_from_image(image_path: str, fields_json: str) -> str:
    """Extract structured fields from an image using Mirage.

    Args:
        image_path: Path to the image (absolute or relative to workspace).
        fields_json: JSON object of field specs, e.g. '{"theme": {"enum": ["dark", "light"]}, "summary": {"type": "string"}}'.
    """
    try:
        form = json.loads(fields_json)
        if not isinstance(form, dict) or not form:
            return "Error: fields_json must be a non-empty JSON object."
        result = _get_mirage().extract(image_path, form)
        return json.dumps(result, indent=2)
    except Exception as exc:
        return f"Error extracting from '{image_path}': {exc}"


MIRAGE_TOOLS = [mirage_describe_image, mirage_extract_from_image]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Mirage vision model via WSL2 HTTP service")
    parser.add_argument("image", help="Path to the input image")
    parser.add_argument("--weights", default=None, help="Optional path to mirage.cact")
    parser.add_argument("--language", default=None, help="Optional output language")
    parser.add_argument("--raw", action="store_true", help="Print raw JSON response")
    args = parser.parse_args()

    wrapper = MirageWrapper(weights=args.weights)
    res = wrapper.describe(args.image, language=args.language)
    if args.raw:
        print(json.dumps(res, indent=2))
    elif isinstance(res, dict):
        print(_format_mirage_summary(res))
    else:
        print(res)


if __name__ == "__main__":
    main()
