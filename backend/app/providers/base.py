"""Abstract base classes for pluggable Image, TTS, and Video AI providers."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class AssetSpec:
    asset_id: str
    kind: str  # "character" | "location" | "prop" | "custom"
    prompt: str


@dataclass
class VoiceProfile:
    voice_id: str
    voice_description: str = ""
    language: str = "English"
    ref_audio_key: str | None = None
    ref_text: str | None = None


@dataclass
class SfxCueSpec:
    clip_index: int = 0
    offset_seconds: float = 0.0
    kind: str = ""
    volume_db: float = -18.0
    duration_seconds: float | None = None


@dataclass
class AudioResult:
    object_key: str
    duration_seconds: float


@dataclass
class ClipSpec:
    index: int
    script: str
    duration_seconds: float
    asset_ids: list[str] = field(default_factory=list)
    use_previous_frame: bool = False
    keyframe_prompt: str | None = None
    speaker: str | None = None
    dialogue: str | None = None
    voice_instruct: str | None = None
    lead_in_seconds: float = 0.15
    tail_seconds: float = 0.35
    allow_camera_look: bool = False
    mic_distance: str = "close"
    offscreen_narration: bool = False


class ImageProvider(ABC):
    last_execution_seconds: float = 0.0

    @abstractmethod
    async def generate_image(
        self,
        *,
        prompt: str,
        aspect_ratio: str,
        output_key: str,
        seed: int = 42,
    ) -> str:
        ...

    async def compose_keyframe(
        self,
        *,
        prompt: str,
        reference_image_keys: list[str],
        aspect_ratio: str,
        output_key: str,
        seed: int = 42,
    ) -> str:
        return await self.generate_image(
            prompt=prompt,
            aspect_ratio=aspect_ratio,
            output_key=output_key,
            seed=seed,
        )


class TTSProvider(ABC):
    last_execution_seconds: float = 0.0

    @abstractmethod
    async def generate_audio(
        self,
        *,
        text: str,
        output_key: str,
        language: str = "English",
        instruct: str = "",
        ref_audio_key: str | None = None,
        ref_text: str | None = None,
    ) -> AudioResult:
        ...


class VideoProvider(ABC):
    last_execution_seconds: float = 0.0

    @abstractmethod
    async def generate_clip(
        self,
        *,
        prompt: str,
        duration_seconds: float,
        aspect_ratio: str,
        output_key: str,
        reference_image_key: str | None = None,
        reference_image_keys: list[str] | None = None,
        previous_frame_key: str | None = None,
        previous_frame_strength: float | None = None,
        audio_key: str | None = None,
        negative_prompt: str | None = None,
        seed: int = 42,
    ) -> str:
        ...
