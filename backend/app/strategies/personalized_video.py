"""Personalized Video strategy: user provides clip scripts (<= 10s) and image/video/prompt resources."""

from __future__ import annotations

from pydantic import BaseModel

from app.providers.base import AssetSpec, ClipSpec
from app.providers.registry import ProviderBundle
from app.strategies.base import ExecutionPlan, ProgressCallback, VideoGenerationStrategy
from app.strategies.schemas import PersonalizedVideoPayload


class PersonalizedVideoStrategy(VideoGenerationStrategy):
    name = "personalized_video"
    label = "Personalized Video"
    description = "Write your own clip scripts and attach images, videos, or AI image prompts."
    enabled = True
    payload_model = PersonalizedVideoPayload

    async def build_plan(
        self,
        payload: BaseModel,
        providers: ProviderBundle,
        report_progress: ProgressCallback,
    ) -> ExecutionPlan:
        assert isinstance(payload, PersonalizedVideoPayload)
        await report_progress("Preparing your clips and resources", 10)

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

        clips = [
            ClipSpec(
                index=idx,
                script=clip.script,
                duration_seconds=clip.duration_seconds,
                asset_ids=list(clip.resource_ids),
                use_previous_frame=clip.use_previous_frame,
                keyframe_prompt=clip.keyframe_prompt.strip() if clip.keyframe_prompt else None,
            )
            for idx, clip in enumerate(payload.clips)
        ]

        return ExecutionPlan(
            title=payload.title,
            video_type=self.name,
            aspect_ratio=payload.aspect_ratio,
            style_guide=payload.style_guide.strip(),
            audio_guide=payload.audio_guide.strip(),
            seed=payload.seed,
            assets_to_generate=assets_to_generate,
            preexisting_assets=preexisting_assets,
            preexisting_asset_kinds=preexisting_asset_kinds,
            clips=clips,
        )
