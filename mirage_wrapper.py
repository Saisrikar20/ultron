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


@tool
def mirage_describe_image(image_path: str, language: str | None = None) -> str:
    """Describe an image using the local Cactus-Compute Mirage vision model."""
    result = _get_mirage().describe(image_path, language=language)
    return str(result)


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
