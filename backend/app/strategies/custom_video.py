"""Custom Video strategy: AI writes script (clips <= 10s) and asset prompts from user criteria."""

from __future__ import annotations

from pydantic import BaseModel

from app.providers.registry import ProviderBundle
from app.strategies.base import ExecutionPlan, ProgressCallback, VideoGenerationStrategy
from app.strategies.schemas import CustomVideoPayload


class CustomVideoStrategy(VideoGenerationStrategy):
    name = "custom_video"
    label = "Custom Video"
    description = "Pick character style, genre, length, and aspect ratio — AI writes and directs everything."
    enabled = True
    payload_model = CustomVideoPayload

    async def build_plan(
        self,
        payload: BaseModel,
        providers: ProviderBundle,
        report_progress: ProgressCallback,
    ) -> ExecutionPlan:
        assert isinstance(payload, CustomVideoPayload)
        await report_progress("Generating script and clip breakdown", 10)
        script_plan = await providers.script.generate_script(
            genre=payload.genre,
            character_type=payload.character_type,
            min_length_seconds=payload.min_length_seconds,
            max_length_seconds=payload.max_length_seconds,
            aspect_ratio=payload.aspect_ratio,
        )
        return ExecutionPlan(
            title=script_plan.title,
            video_type=self.name,
            aspect_ratio=payload.aspect_ratio,
            style_guide=script_plan.style_guide,
            audio_guide=script_plan.audio_guide,
            assets_to_generate=script_plan.assets,
            preexisting_assets={},
            voice_cast=script_plan.voice_cast,
            clips=script_plan.clips,
            ambient_sound=script_plan.ambient_sound,
            sfx_cues=script_plan.sfx_cues,
            captions=script_plan.captions,
        )
