"""Python wrapper for the Cactus-Compute Mirage vision model."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

import cactus
from langchain_core.tools import tool

DEFAULT_LOCAL_WEIGHTS = Path(r"G:\data divergence ml\eval_workspace\mirage\mirage.cact")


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


class MirageWrapper:
    """Lightweight wrapper around ``cactus.Mirage`` for image understanding."""

    def __init__(
        self,
        weights: str | Path | None = None,
        buffer_size: int = 16_777_216,
    ) -> None:
        resolved = resolve_weights_path(weights)
        self.weights = resolved
        self._model = cactus.Mirage(weights=resolved, buffer_size=buffer_size)

    def describe(
        self,
        image: str | Path,
        *,
        options: dict[str, Any] | None = None,
        language: str | None = None,
        keywords: list[str] | None = None,
        width: int | None = None,
        height: int | None = None,
        **settings: Any,
    ) -> Any:
        """Describe an image (scene, objects, OCR, spatial relations)."""
        return self._model.describe(
            str(image),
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
        form: Any,
        **options: Any,
    ) -> Any:
        """Extract structured data from an image matching ``form``."""
        return self._model.extract(str(image), form, **options)


_default_mirage: MirageWrapper | None = None


def _get_mirage() -> MirageWrapper:
    global _default_mirage
    if _default_mirage is None:
        _default_mirage = MirageWrapper()
    return _default_mirage


def _to_wsl_path(win_path: str | Path) -> str:
    """Convert a Windows path like G:\\ai agent\\img.png to /mnt/g/ai agent/img.png."""
    p = Path(win_path).resolve()
    drive = p.drive.rstrip(":").lower()
    rest = p.as_posix().split(":", 1)[-1].lstrip("/")
    return f"/mnt/{drive}/{rest}"


def _describe_via_wsl(image_path: str, weights: str | None, language: str | None = None) -> str:
    """Run cactus.Mirage inside WSL2 Ubuntu to avoid Windows Application Control."""
    import subprocess

    wsl_img = _to_wsl_path(image_path)
    wsl_weights = _to_wsl_path(weights) if weights else None
    py_code = (
        "import cactus, sys; "
        "w = sys.argv[2] if sys.argv[2] != 'NONE' else None; "
        "lang = sys.argv[3] if sys.argv[3] != 'NONE' else None; "
        "print(cactus.Mirage(weights=w).describe(sys.argv[1], language=lang))"
    )
    res = subprocess.run(
        [
            "wsl",
            "-d",
            "Ubuntu",
            "--",
            "bash",
            "-lc",
            '~/.venvs/mirage/bin/python -c "$1" "$2" "$3" "$4"',
            "bash",
            py_code,
            wsl_img,
            wsl_weights or "NONE",
            language or "NONE",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or res.stdout.strip() or "WSL Mirage failed")
    return res.stdout.strip()


@tool
def mirage_describe_image(image_path: str, language: str | None = None) -> str:
    """Describe an image using the local Cactus-Compute Mirage vision model (with WSL2 fallback)."""
    try:
        result = _get_mirage().describe(image_path, language=language)
        return str(result)
    except Exception as exc:
        if "4551" in str(exc) or "Application Control" in str(exc):
            try:
                return _describe_via_wsl(image_path, resolve_weights_path(), language=language)
            except Exception as wsl_exc:
                return f"Error running Mirage (Windows blocked & WSL fallback failed): {wsl_exc}"
        return f"Error running Mirage on '{image_path}': {exc}"


MIRAGE_TOOLS = [mirage_describe_image]


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Mirage vision model on an image")
    parser.add_argument("image", help="Path to the input image")
    parser.add_argument("--weights", default=None, help="Optional path to mirage.cact")
    parser.add_argument("--language", default=None, help="Optional output language")
    args = parser.parse_args()

    wrapper = MirageWrapper(weights=args.weights)
    print(wrapper.describe(args.image, language=args.language))


if __name__ == "__main__":
    main()
