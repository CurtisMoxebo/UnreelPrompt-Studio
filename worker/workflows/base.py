"""Shared resolution and frame-count utilities for video and image workflows."""

from __future__ import annotations

ASPECT_DIMENSIONS: dict[str, tuple[int, int]] = {
    "9:16": (768, 1280),
    "16:9": (1280, 768),
}

# Base latent generation resolution (upscaled 2x by LTX-2.5 spatial upscaler)
LTX_BASE_DIMENSIONS: dict[str, tuple[int, int]] = {
    "9:16": (544, 960),
    "16:9": (960, 544),
}


def resolve_image_dimensions(aspect_ratio: str) -> tuple[int, int]:
    if aspect_ratio not in ASPECT_DIMENSIONS:
        raise ValueError(f"Unsupported aspect_ratio: {aspect_ratio!r}. Expected one of {list(ASPECT_DIMENSIONS)}")
    return ASPECT_DIMENSIONS[aspect_ratio]


def resolve_video_dimensions(aspect_ratio: str) -> tuple[int, int]:
    if aspect_ratio not in LTX_BASE_DIMENSIONS:
        raise ValueError(f"Unsupported aspect_ratio: {aspect_ratio!r}. Expected one of {list(LTX_BASE_DIMENSIONS)}")
    return LTX_BASE_DIMENSIONS[aspect_ratio]


def seconds_to_ltx_frames(duration_seconds: float, fps: int = 24) -> int:
    """LTX-2.5 requires frame counts of the form 8*n + 1. Caps at 10s per scene."""
    if duration_seconds <= 0 or duration_seconds > 10:
        raise ValueError(f"Scene duration must be in (0, 10], got {duration_seconds}")
    raw = max(9, round(duration_seconds * fps))
    # Snap to nearest 8*n + 1
    n = max(1, round((raw - 1) / 8))
    return 8 * n + 1
