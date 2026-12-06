"""End-to-end video generation orchestrator executed sequentially by SingleUserQueueManager."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.db.models import VideoRecord
from app.pipeline.ffmpeg_stitcher import FFmpegStitcher
from app.pipeline.queue_manager import GenerationJob
from app.providers.registry import ProviderBundle
from app.storage.r2 import StorageProvider
from app.strategies.registry import get_strategy


class VideoPipelineOrchestrator:
    def __init__(
        self,
        *,
        providers: ProviderBundle,
        storage: StorageProvider,
        session_factory: Callable[[], sessionmaker[Session]],
        stitcher: FFmpegStitcher | None = None,
        gpu_cost_per_second: float = 0.000525,
    ) -> None:
        self.providers = providers
        self.storage = storage
        self._get_session_factory = session_factory
        self.stitcher = stitcher or FFmpegStitcher()
        self.gpu_cost_per_second = gpu_cost_per_second

    async def run_job(self, job: GenerationJob) -> None:
        started_at = time.monotonic()
        strategy = get_strategy(job.video_type)
        validated = strategy.validate_payload(job.payload)
        job.add_log(f"Validated payload for strategy '{strategy.name}'")

        async def report(stage: str, pct: int) -> None:
            job.stage = stage
            job.progress_percent = pct
            job.add_log(f"[{pct}%] {stage}")

        # 1. Script / Plan
        job.set_step("script", "in_progress")
        t_plan = time.monotonic()
        plan = await strategy.build_plan(validated, self.providers, report)
        job.title = plan.title
        job.set_step("script", "done")
        job.progress_percent = 15
        job.add_log(
            f"Plan ready in {time.monotonic() - t_plan:.2f}s: title={plan.title!r}, "
            f"aspect={plan.aspect_ratio}, assets_to_generate={len(plan.assets_to_generate)}, "
            f"preexisting_assets={len(plan.preexisting_assets)}, scenes={len(plan.scenes)}"
        )
        for s in plan.scenes:
            preview = s.script[:90].replace("\n", " ")
            job.add_log(
                f"  Scene {s.index + 1}: {s.duration_seconds}s | prev_frame={s.use_previous_frame} | "
                f"assets={s.asset_ids} | {preview!r}"
            )

        temp_keys_to_cleanup: list[str] = []
        asset_keys: dict[str, str] = dict(plan.preexisting_assets)
        total_gpu_seconds = 0.0

        # 2. Generate reference images (characters, locations, prompt resources)
        job.set_step("assets", "in_progress")
        total_assets = len(plan.assets_to_generate)
        for idx, asset in enumerate(plan.assets_to_generate):
            pct = 15 + int(((idx + 1) / max(1, total_assets)) * 20)
            await report(f"Generating reference image {idx + 1}/{total_assets} ({asset.kind})", pct)
            key = f"tmp/{job.job_id}/assets/{asset.asset_id}.png"
            t_img = time.monotonic()
            generated_key = await self.providers.image.generate_image(
                prompt=asset.prompt,
                aspect_ratio=plan.aspect_ratio,
                output_key=key,
                seed=100 + idx,
            )
            img_gpu_sec = float(getattr(self.providers.image, "last_execution_seconds", 0.0))
            total_gpu_seconds += img_gpu_sec
            asset_keys[asset.asset_id] = generated_key
            temp_keys_to_cleanup.append(generated_key)
            job.add_log(
                f"Generated asset '{asset.asset_id}' ({asset.kind}) -> {generated_key} "
                f"in {time.monotonic() - t_img:.2f}s (gpu={img_gpu_sec:.2f}s)"
            )
        job.set_step("assets", "done")
        job.progress_percent = 35

        # 3. Generate each scene (<= 10s), carrying last frame forward when requested
        job.set_step("scenes", "in_progress")
        total_scenes = len(plan.scenes)
        scene_local_paths: list[Path] = []
        last_frame_key: str | None = None

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            for idx, scene in enumerate(plan.scenes):
                pct = 35 + int((idx / max(1, total_scenes)) * 50)
                await report(
                    f"Generating scene {idx + 1}/{total_scenes} ({scene.duration_seconds:.0f}s)",
                    pct,
                )

                # Choose reference image: previous scene's last frame if requested, else first linked asset
                ref_key: str | None = None
                if scene.use_previous_frame and last_frame_key:
                    ref_key = last_frame_key
                elif scene.asset_ids:
                    for aid in scene.asset_ids:
                        if aid in asset_keys:
                            ref_key = asset_keys[aid]
                            break

                scene_key = f"tmp/{job.job_id}/scenes/scene_{idx:02d}.mp4"
                job.add_log(
                    f"Submitting scene {idx + 1}/{total_scenes} to video provider "
                    f"(duration={scene.duration_seconds}s, ref={ref_key or 'none'})"
                )
                t_scene = time.monotonic()
                out_key = await self.providers.video.generate_scene(
                    prompt=scene.script,
                    duration_seconds=scene.duration_seconds,
                    aspect_ratio=plan.aspect_ratio,
                    output_key=scene_key,
                    reference_image_key=ref_key,
                    seed=200 + idx,
                )
                scene_gpu_sec = float(getattr(self.providers.video, "last_execution_seconds", 0.0))
                total_gpu_seconds += scene_gpu_sec
                temp_keys_to_cleanup.append(out_key)
                job.add_log(
                    f"Scene {idx + 1}/{total_scenes} generated -> {out_key} "
                    f"in {time.monotonic() - t_scene:.2f}s (gpu={scene_gpu_sec:.2f}s)"
                )

                local_scene = self.storage.download_file(out_key, tmp_root / f"scene_{idx:02d}.mp4")
                scene_local_paths.append(local_scene)
                job.add_log(
                    f"Downloaded scene {idx + 1} locally ({local_scene.stat().st_size} bytes)"
                )

                # Extract last frame if the next scene needs continuity
                if idx + 1 < total_scenes and plan.scenes[idx + 1].use_previous_frame:
                    frame_local = self.stitcher.extract_last_frame(
                        local_scene, tmp_root / f"last_frame_{idx:02d}.png"
                    )
                    last_frame_key = f"tmp/{job.job_id}/frames/last_{idx:02d}.png"
                    self.storage.upload_file(frame_local, last_frame_key, content_type="image/png")
                    temp_keys_to_cleanup.append(last_frame_key)
                    job.add_log(f"Extracted & uploaded last frame from scene {idx + 1} -> {last_frame_key}")

            job.set_step("scenes", "done")
            job.progress_percent = 85

            # 4. Stitch scenes together
            job.set_step("stitch", "in_progress")
            await report("Joining scenes into final video", 90)
            t_stitch = time.monotonic()
            final_local = self.stitcher.stitch_scenes(scene_local_paths, tmp_root / "final.mp4")
            final_size = final_local.stat().st_size
            final_key = f"tmp/{job.job_id}/final.mp4"
            self.storage.upload_file(final_local, final_key, content_type="video/mp4")
            job.set_step("stitch", "done")
            job.add_log(
                f"Stitched {len(scene_local_paths)} scene(s) ({final_size} bytes) and uploaded -> {final_key} "
                f"in {time.monotonic() - t_stitch:.2f}s"
            )

        # 5. Clean up all intermediate files in R2 immediately to keep storage near 0
        self.storage.delete_objects(temp_keys_to_cleanup)
        job.add_log(f"Cleaned up {len(temp_keys_to_cleanup)} intermediate storage object(s)")

        # 6. Persist VideoRecord in MariaDB
        job.set_step("save", "in_progress")
        await report("Saving generation metadata", 96)
        elapsed = round(time.monotonic() - started_at, 2)
        total_length = round(sum(s.duration_seconds for s in plan.scenes), 2)
        gpu_exec_rounded = round(total_gpu_seconds, 2)
        estimated_cost = round(gpu_exec_rounded * self.gpu_cost_per_second, 4)
        job.gpu_execution_seconds = gpu_exec_rounded
        job.estimated_cost_usd = estimated_cost

        with self._get_session_factory()() as db:
            record = VideoRecord(
                user_id=job.user_id,
                title=plan.title,
                video_type=plan.video_type,
                aspect_ratio=plan.aspect_ratio,
                length_seconds=total_length,
                generation_time_seconds=elapsed,
                gpu_execution_seconds=gpu_exec_rounded,
                estimated_cost_usd=estimated_cost,
                user_ip=job.user_ip,
                phone_model=job.phone_model,
                r2_object_key=final_key,
                r2_deleted=False,
            )
            db.add(record)
            db.commit()
            db.refresh(record)
            job.video_id = record.id

        job.download_url = self.storage.presigned_download_url(final_key, expires_in=3600)
        job.add_log(
            f"Saved VideoRecord id={job.video_id} (length={total_length}s, "
            f"wall={elapsed}s, gpu={gpu_exec_rounded}s, est_cost=${estimated_cost:.4f} USD)"
        )
