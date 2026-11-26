from __future__ import annotations

from math import sqrt

from .schema import ProductionManifest


PREVIEW_MAX_SECONDS = 3
PREVIEW_MAX_PIXELS = 480 * 270
PREVIEW_MAX_DIMENSION = 480


def preview_dimensions(width: int, height: int) -> tuple[int, int]:
    """Return an even-sized preview resolution that preserves the source aspect ratio."""
    if width < 1 or height < 1:
        raise ValueError("Preview source dimensions must be positive")
    scale = min(
        1.0,
        PREVIEW_MAX_DIMENSION / max(width, height),
        sqrt(PREVIEW_MAX_PIXELS / (width * height)),
    )
    preview_width = max(16, int(width * scale) // 2 * 2)
    preview_height = max(16, int(height * scale) // 2 * 2)
    return preview_width, preview_height


def make_preview_manifest(manifest: ProductionManifest) -> ProductionManifest:
    width, height = preview_dimensions(manifest.output.width, manifest.output.height)
    output = manifest.output.model_copy(update={"width": width, "height": height})
    return manifest.model_copy(update={"output": output})
