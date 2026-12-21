"""Strategy interface for pluggable video generation types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from pydantic import BaseModel

from app.providers.base import AssetSpec, ClipSpec, SfxCueSpec, VoiceProfile
from app.providers.registry import ProviderBundle


@dataclass
class ExecutionPlan:
    title: str
    video_type: str
    aspect_ratio: str
    style_guide: str = ""
    audio_guide: str = ""
    seed: int | None = None
    assets_to_generate: list[AssetSpec] = field(default_factory=list)
    preexisting_assets: dict[str, str] = field(default_factory=dict)  # asset_id -> r2 object_key
    preexisting_asset_kinds: dict[str, str] = field(default_factory=dict)  # asset_id -> kind
    voice_cast: dict[str, VoiceProfile] = field(default_factory=dict)
    clips: list[ClipSpec] = field(default_factory=list)
    ambient_sound: str = "room_tone"
    ambient_volume_db: float = -40.5
    room_reverb: str = "auto"
    sfx_cues: list[SfxCueSpec] = field(default_factory=list)
    captions: bool = True


ProgressCallback = Callable[[str, int], Awaitable[None]]


class VideoGenerationStrategy(ABC):
    """Extend this class and register it in strategies/registry.py to add a new generation mode."""

    name: str
    label: str
    description: str
    enabled: bool = True
    payload_model: type[BaseModel]

    @abstractmethod
    async def build_plan(
        self,
        payload: BaseModel,
        providers: ProviderBundle,
        report_progress: ProgressCallback,
    ) -> ExecutionPlan:
        ...

    def validate_payload(self, raw_payload: dict[str, Any]) -> BaseModel:
        return self.payload_model.model_validate(raw_payload)
