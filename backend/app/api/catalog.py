"""Catalog endpoint exposing available generation modes, genres, character types, and aspect ratios."""

from __future__ import annotations

from fastapi import APIRouter

from app.strategies.registry import list_strategies
from app.strategies.schemas import ASPECT_RATIOS, CHARACTER_TYPES, VIDEO_GENRES

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("")
def get_catalog() -> dict[str, object]:
    return {
        "generation_types": list_strategies(),
        "character_types": CHARACTER_TYPES,
        "video_genres": VIDEO_GENRES,
        "aspect_ratios": ASPECT_RATIOS,
        "max_scene_length_seconds": 10,
    }
