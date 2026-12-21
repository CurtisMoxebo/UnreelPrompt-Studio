"""Shared schemas and catalog definitions for video generation types."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

CharacterType = Literal["animated", "real_human"]
AspectRatio = Literal["9:16", "16:9"]

CHARACTER_TYPES: list[dict[str, str]] = [
    {"id": "animated", "label": "Animated Characters", "description": "Stylized 2D/3D animation"},
    {"id": "real_human", "label": "Real Human Beings", "description": "Photorealistic live-action"},
]

VIDEO_GENRES: list[dict[str, str]] = [
    {"id": "romance", "label": "Romance"},
    {"id": "comedy", "label": "Comedy"},
    {"id": "action", "label": "Action"},
    {"id": "scifi", "label": "Sci-Fi"},
    {"id": "horror", "label": "Horror"},
    {"id": "thriller", "label": "Thriller"},
    {"id": "drama", "label": "Drama"},
    {"id": "fantasy", "label": "Fantasy"},
    {"id": "mystery", "label": "Mystery"},
    {"id": "motivational", "label": "Motivational"},
    {"id": "documentary", "label": "Documentary"},
]

ASPECT_RATIOS: list[dict[str, str]] = [
    {"id": "9:16", "label": "9:16 (Vertical / Reels & TikTok)"},
    {"id": "16:9", "label": "16:9 (Landscape / YouTube)"},
]

VALID_GENRE_IDS = {g["id"] for g in VIDEO_GENRES}


class CustomVideoPayload(BaseModel):
    character_type: CharacterType = "real_human"
    genre: str = Field(default="comedy")
    min_length_seconds: int = Field(default=15, ge=5, le=120)
    max_length_seconds: int = Field(default=30, ge=5, le=180)
    aspect_ratio: AspectRatio = "9:16"
    phone_model: str = Field(default="Unknown Device", max_length=128)

    @model_validator(mode="after")
    def validate_bounds(self) -> "CustomVideoPayload":
        if self.genre not in VALID_GENRE_IDS:
            raise ValueError(f"Unsupported genre {self.genre!r}. Valid: {sorted(VALID_GENRE_IDS)}")
        if self.min_length_seconds > self.max_length_seconds:
            raise ValueError("min_length_seconds cannot exceed max_length_seconds")
        return self


class PersonalizedResource(BaseModel):
    resource_id: str = Field(min_length=1, max_length=64)
    kind: Literal["image", "video", "audio", "prompt"]
    label: str = Field(default="", max_length=120)
    object_key: str | None = Field(default=None, max_length=512)
    prompt: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_resource(self) -> "PersonalizedResource":
        if self.kind in ("image", "video", "audio") and not self.object_key:
            raise ValueError(f"Resource {self.resource_id!r} of kind {self.kind!r} requires object_key")
        if self.kind == "prompt" and not (self.prompt and self.prompt.strip()):
            raise ValueError(f"Resource {self.resource_id!r} of kind 'prompt' requires a non-empty prompt")
        return self


class VoiceSpec(BaseModel):
    voice_description: str = Field(default="", max_length=1000)
    language: str = Field(default="English", max_length=32)
    ref_audio_key: str | None = Field(default=None, max_length=512)
    ref_text: str | None = Field(default=None, max_length=1000)


class SfxCueInput(BaseModel):
    clip_index: int = Field(default=0, ge=0, le=60)
    offset_seconds: float = Field(default=0.0, ge=0.0, le=10.0)
    kind: str = Field(min_length=1, max_length=64)
    volume_db: float = Field(default=-18.0, ge=-50.0, le=-3.0)
    duration_seconds: float | None = Field(default=None, gt=0.0, le=15.0)


class PersonalizedClipInput(BaseModel):
    script: str = Field(min_length=3, max_length=10000)
    duration_seconds: float = Field(default=5.0, gt=0, le=10.0)
    resource_ids: list[str] = Field(default_factory=list)
    use_previous_frame: bool = False
    keyframe_prompt: str | None = Field(default=None, max_length=3000)
    speaker: str | None = Field(default=None, max_length=64)
    dialogue: str | None = Field(default=None, max_length=2000)
    voice_instruct: str | None = Field(default=None, max_length=1000)
    lead_in_seconds: float = Field(default=0.15, ge=0.0, le=3.0)
    tail_seconds: float = Field(default=0.35, ge=0.0, le=4.0)
    allow_camera_look: bool = False


class PersonalizedVideoPayload(BaseModel):
    title: str = Field(default="My Personalized Video", min_length=1, max_length=255)
    aspect_ratio: AspectRatio = "9:16"
    style_guide: str = Field(default="", max_length=3000)
    audio_guide: str = Field(default="", max_length=3000)
    seed: int | None = Field(default=None, ge=0, le=2147483647)
    voice_cast: dict[str, VoiceSpec] = Field(default_factory=dict)
    ambient_sound: str = Field(default="room_tone", max_length=64)
    ambient_volume_db: float = Field(default=-40.5, ge=-60.0, le=-15.0)
    room_reverb: Literal["auto", "cabin", "room", "outdoor", "none"] = "auto"
    sfx_cues: list[SfxCueInput] = Field(default_factory=list)
    captions: bool = True
    resources: list[PersonalizedResource] = Field(default_factory=list)
    clips: list[PersonalizedClipInput] = Field(min_length=1, max_length=60)
    phone_model: str = Field(default="Unknown Device", max_length=128)
