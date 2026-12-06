"""Personalized Video strategy: user provides scene scripts (<= 10s) and image/video/prompt resources."""

from __future__ import annotations

from pydantic import BaseModel

from app.providers.base import AssetSpec, SceneSpec
from app.providers.registry import ProviderBundle
from app.strategies.base import ExecutionPlan, ProgressCallback, VideoGenerationStrategy
from app.strategies.schemas import PersonalizedVideoPayload


class PersonalizedVideoStrategy(VideoGenerationStrategy):
    name = "personalized_video"
    label = "Personalized Video"
    description = "Write your own scene scripts and attach images, videos, or AI image prompts."
    enabled = True
    payload_model = PersonalizedVideoPayload

    async def build_plan(
        self,
        payload: BaseModel,
        providers: ProviderBundle,
        report_progress: ProgressCallback,
    ) -> ExecutionPlan:
        assert isinstance(payload, PersonalizedVideoPayload)
        await report_progress("Preparing your scenes and resources", 10)

        assets_to_generate: list[AssetSpec] = []
        preexisting_assets: dict[str, str] = {}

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

        scenes = [
            SceneSpec(
                index=idx,
                script=scene.script,
                duration_seconds=scene.duration_seconds,
                asset_ids=list(scene.resource_ids),
                use_previous_frame=scene.use_previous_frame,
            )
            for idx, scene in enumerate(payload.scenes)
        ]

        return ExecutionPlan(
            title=payload.title,
            video_type=self.name,
            aspect_ratio=payload.aspect_ratio,
            assets_to_generate=assets_to_generate,
            preexisting_assets=preexisting_assets,
            scenes=scenes,
        )
