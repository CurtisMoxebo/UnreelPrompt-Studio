"""Unified schemas and execution plan builder for the single video generation mode."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.providers.base import AssetSpec, ClipSpec, SfxCueSpec, VoiceProfile

AspectRatio = Literal["9:16", "16:9"]
VisualStyle = Literal["live_action", "anime", "stylized"]


class MediaResource(BaseModel):
    resource_id: str = Field(min_length=1, max_length=64)
    kind: Literal["image", "video", "audio", "prompt"]
    label: str = Field(default="", max_length=120)
    object_key: str | None = Field(default=None, max_length=512)
    prompt: str | None = Field(default=None, max_length=5000)

    @model_validator(mode="after")
    def validate_resource(self) -> "MediaResource":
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


class ClipInput(BaseModel):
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
    mic_distance: Literal["close", "mid", "far"] = "close"
    offscreen_narration: bool = False


class VideoGenerationRequest(BaseModel):
    title: str = Field(default="Untitled Video", min_length=1, max_length=255)
    aspect_ratio: AspectRatio = "9:16"
    visual_style: VisualStyle = "live_action"
    style_guide: str = Field(default="", max_length=3000)
    audio_guide: str = Field(default="", max_length=3000)
    seed: int | None = Field(default=None, ge=0, le=2147483647)
    voice_cast: dict[str, VoiceSpec] = Field(default_factory=dict)
    ambient_sound: str = Field(default="room_tone", max_length=64)
    ambient_volume_db: float = Field(default=-40.5, ge=-60.0, le=-15.0)
    background_audio_key: str | None = Field(default=None, max_length=512)
    background_audio_start_seconds: float = Field(default=0.0, ge=0.0, le=3600.0)
    background_audio_volume_db: float = Field(default=-8.0, ge=-40.0, le=6.0)
    room_reverb: Literal["auto", "cabin", "room", "outdoor", "none"] = "auto"
    sfx_cues: list[SfxCueInput] = Field(default_factory=list)
    captions: bool = True
    resources: list[MediaResource] = Field(default_factory=list)
    clips: list[ClipInput] = Field(min_length=1, max_length=60)
    phone_model: str = Field(default="Director Studio CLI", max_length=128)


@dataclass
class VideoPlan:
    title: str
    aspect_ratio: str
    visual_style: str = "live_action"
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
    background_audio_key: str | None = None
    background_audio_start_seconds: float = 0.0
    background_audio_volume_db: float = -8.0
    room_reverb: str = "auto"
    sfx_cues: list[SfxCueSpec] = field(default_factory=list)
    captions: bool = True


def build_video_plan(payload: VideoGenerationRequest) -> VideoPlan:
    """Convert a validated VideoGenerationRequest into an executable VideoPlan."""
    assets_to_generate: list[AssetSpec] = []
    preexisting_assets: dict[str, str] = {}
    preexisting_asset_kinds: dict[str, str] = {}

    for res in payload.resources:
        if res.kind == "prompt":
            assets_to_generate.append(
                AssetSpec(
                    asset_id=res.resource_id,
                    kind="custom",
                    prompt=res.prompt or "",
                )
            )
        elif res.object_key:
            preexisting_assets[res.resource_id] = res.object_key
            preexisting_asset_kinds[res.resource_id] = res.kind

    voice_cast = {
        vid: VoiceProfile(
            voice_id=vid,
            voice_description=spec.voice_description.strip(),
            language=spec.language,
            ref_audio_key=spec.ref_audio_key,
            ref_text=spec.ref_text.strip() if spec.ref_text else None,
        )
        for vid, spec in payload.voice_cast.items()
    }

    sfx_cues = [
        SfxCueSpec(
            clip_index=cue.clip_index,
            offset_seconds=cue.offset_seconds,
            kind=cue.kind.strip().lower(),
            volume_db=cue.volume_db,
            duration_seconds=cue.duration_seconds,
        )
        for cue in payload.sfx_cues
    ]

    clips = [
        ClipSpec(
            index=idx,
            script=clip.script,
            duration_seconds=clip.duration_seconds,
            asset_ids=list(clip.resource_ids),
            use_previous_frame=clip.use_previous_frame,
            keyframe_prompt=clip.keyframe_prompt.strip() if clip.keyframe_prompt else None,
            speaker=clip.speaker.strip() if clip.speaker else None,
            dialogue=clip.dialogue.strip() if clip.dialogue else None,
            voice_instruct=clip.voice_instruct.strip() if clip.voice_instruct else None,
            lead_in_seconds=clip.lead_in_seconds,
            tail_seconds=clip.tail_seconds,
            allow_camera_look=clip.allow_camera_look,
            mic_distance=clip.mic_distance,
            offscreen_narration=clip.offscreen_narration,
        )
        for idx, clip in enumerate(payload.clips)
    ]

    return VideoPlan(
        title=payload.title,
        aspect_ratio=payload.aspect_ratio,
        visual_style=payload.visual_style,
        style_guide=payload.style_guide.strip(),
        audio_guide=payload.audio_guide.strip(),
        seed=payload.seed,
        assets_to_generate=assets_to_generate,
        preexisting_assets=preexisting_assets,
        preexisting_asset_kinds=preexisting_asset_kinds,
        voice_cast=voice_cast,
        clips=clips,
        ambient_sound=payload.ambient_sound.strip().lower(),
        ambient_volume_db=payload.ambient_volume_db,
        background_audio_key=payload.background_audio_key,
        background_audio_start_seconds=payload.background_audio_start_seconds,
        background_audio_volume_db=payload.background_audio_volume_db,
        room_reverb=payload.room_reverb,
        sfx_cues=sfx_cues,
        captions=payload.captions,
    )
