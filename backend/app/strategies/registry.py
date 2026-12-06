"""Registry for pluggable video generation strategies."""

from __future__ import annotations

from app.strategies.base import VideoGenerationStrategy
from app.strategies.custom_video import CustomVideoStrategy
from app.strategies.personalized_video import PersonalizedVideoStrategy

STRATEGY_REGISTRY: dict[str, VideoGenerationStrategy] = {}


def register_strategy(strategy: VideoGenerationStrategy) -> None:
    STRATEGY_REGISTRY[strategy.name] = strategy


def get_strategy(name: str) -> VideoGenerationStrategy:
    if name not in STRATEGY_REGISTRY:
        raise KeyError(
            f"Unknown generation type {name!r}. Available: {sorted(STRATEGY_REGISTRY)}"
        )
    return STRATEGY_REGISTRY[name]


def list_strategies() -> list[dict[str, object]]:
    items = [
        {
            "id": s.name,
            "label": s.label,
            "description": s.description,
            "enabled": s.enabled,
        }
        for s in STRATEGY_REGISTRY.values()
    ]
    # Placeholder for the 3rd Home option (to be implemented later)
    items.append(
        {
            "id": "custom_prompt",
            "label": "Custom Prompt",
            "description": "Free-form AI prompt studio (coming soon).",
            "enabled": False,
        }
    )
    return items


# Register built-in strategies
register_strategy(CustomVideoStrategy())
register_strategy(PersonalizedVideoStrategy())
