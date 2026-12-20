"""End-to-end video generation orchestrator executed sequentially by SingleUserQueueManager."""

from __future__ import annotations

import tempfile
import time
import zlib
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
            f"preexisting_assets={len(plan.preexisting_assets)}, clips={len(plan.clips)}"
        )
        for c in plan.clips:
            preview = c.script[:90].replace("\n", " ")
            job.add_log(
                f"  Clip {c.index + 1}: {c.duration_seconds}s | prev_frame={c.use_previous_frame} | "
                f"assets={c.asset_ids} | {preview!r}"
            )

        temp_keys_to_cleanup: list[str] = []
        asset_keys: dict[str, str] = dict(plan.preexisting_assets)
        asset_kinds: dict[str, str] = dict(plan.preexisting_asset_kinds)
        total_gpu_seconds = 0.0
        base_seed = (
            plan.seed
            if plan.seed is not None
            else (zlib.crc32(job.job_id.encode("utf-8")) % 100000) + 1000
        )

        # 1b. Audio-First TTS stage (Qwen3-TTS) — runs BEFORE ComfyUI loads Flux/LTX so zero VRAM conflict!
        clip_audio_keys: dict[int, str] = {}
        clips_with_dialogue = [c for c in plan.clips if c.dialogue]
        if clips_with_dialogue and self.providers.tts is not None:
            speaker_anchors: dict[str, tuple[str, str]] = {}
            for vid, vp in plan.voice_cast.items():
                if vp.ref_audio_key:
                    speaker_anchors[vid] = (vp.ref_audio_key, vp.ref_text or "")

            with tempfile.TemporaryDirectory() as audio_tmp:
                audio_tmp_root = Path(audio_tmp)
                for c_idx, clip in enumerate(clips_with_dialogue):
                    await report(
                        f"Generating locked voice audio {c_idx + 1}/{len(clips_with_dialogue)}",
                        12 + int(((c_idx + 1) / max(1, len(clips_with_dialogue))) * 5),
                    )
                    speaker_id = clip.speaker or f"speaker_{clip.index}"
                    vp = plan.voice_cast.get(speaker_id)
                    language = vp.language if vp else "English"
                    base_desc = vp.voice_description if vp else ""
                    instruct = ". ".join(p for p in (base_desc, clip.voice_instruct or "") if p)

                    ref_audio_key: str | None = None
                    ref_text: str | None = None
                    if speaker_id in speaker_anchors:
                        ref_audio_key, ref_text = speaker_anchors[speaker_id]

                    raw_wav_key = f"tmp/{job.job_id}/audio/raw_clip_{clip.index:02d}.wav"
                    t_tts = time.monotonic()
                    audio_res = await self.providers.tts.generate_audio(
                        text=clip.dialogue or "",
                        output_key=raw_wav_key,
                        language=language,
                        instruct=instruct,
                        ref_audio_key=ref_audio_key,
                        ref_text=ref_text,
                    )
                    tts_gpu_sec = float(getattr(self.providers.tts, "last_execution_seconds", 0.0))
                    total_gpu_seconds += tts_gpu_sec
                    temp_keys_to_cleanup.append(audio_res.object_key)

                    # Save first synthesized line as voice anchor so all subsequent lines by this
                    # speaker clone the exact same voice identity!
                    if speaker_id not in speaker_anchors:
                        speaker_anchors[speaker_id] = (audio_res.object_key, clip.dialogue or "")

                    # Fit clip duration cleanly to lead_in + speech + tail (capped at 10.0s LTX max)
                    needed_dur = round(
                        min(10.0, max(clip.duration_seconds, clip.lead_in_seconds + audio_res.duration_seconds + clip.tail_seconds)),
                        2,
                    )
                    clip.duration_seconds = needed_dur

                    local_raw = self.storage.download_file(
                        audio_res.object_key, audio_tmp_root / f"raw_{clip.index:02d}.wav"
                    )
                    local_padded = self.stitcher.pad_audio_to_duration(
                        local_raw,
                        audio_tmp_root / f"padded_{clip.index:02d}.wav",
                        lead_in_seconds=clip.lead_in_seconds,
                        target_duration_seconds=clip.duration_seconds,
                    )
                    padded_key = f"tmp/{job.job_id}/audio/clip_{clip.index:02d}.wav"
                    self.storage.upload_file(local_padded, padded_key, content_type="audio/wav")
                    temp_keys_to_cleanup.append(padded_key)
                    clip_audio_keys[clip.index] = padded_key

                    mode = "voice_clone" if ref_audio_key else "voice_design"
                    job.add_log(
                        f"Generated TTS audio for clip {clip.index + 1} (speaker={speaker_id}, mode={mode}, "
                        f"speech={audio_res.duration_seconds:.2f}s -> clip={clip.duration_seconds:.2f}s) "
                        f"in {time.monotonic() - t_tts:.2f}s (gpu={tts_gpu_sec:.2f}s)"
                    )

        # 2. Generate reference images (characters, locations, prompt resources)
        job.set_step("assets", "in_progress")
        total_assets = len(plan.assets_to_generate)
        for idx, asset in enumerate(plan.assets_to_generate):
            pct = 15 + int(((idx + 1) / max(1, total_assets)) * 20)
            await report(f"Generating reference image {idx + 1}/{total_assets} ({asset.kind})", pct)
            key = f"tmp/{job.job_id}/assets/{asset.asset_id}.png"
            t_img = time.monotonic()
            asset_prompt = (
                f"{plan.style_guide}\n\n{asset.prompt}" if plan.style_guide else asset.prompt
            )
            generated_key = await self.providers.image.generate_image(
                prompt=asset_prompt,
                aspect_ratio=plan.aspect_ratio,
                output_key=key,
                seed=base_seed + idx,
            )
            img_gpu_sec = float(getattr(self.providers.image, "last_execution_seconds", 0.0))
            total_gpu_seconds += img_gpu_sec
            asset_keys[asset.asset_id] = generated_key
            asset_kinds[asset.asset_id] = "image"
            temp_keys_to_cleanup.append(generated_key)
            job.add_log(
                f"Generated asset '{asset.asset_id}' ({asset.kind}) -> {generated_key} "
                f"in {time.monotonic() - t_img:.2f}s (gpu={img_gpu_sec:.2f}s)"
            )
        job.set_step("assets", "done")
        job.progress_percent = 35

        # 3. Generate each clip (<= 10s), carrying last frame forward AND preserving multi-reference guides
        job.set_step("clips", "in_progress")
        total_clips = len(plan.clips)
        clip_local_paths: list[Path] = []
        last_frame_key: str | None = None

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)

            # Convert any uploaded video resources into reference frame PNGs so Kontext/LTX can use them
            for aid, kind in list(asset_kinds.items()):
                if kind == "video" and aid in asset_keys:
                    local_vid = self.storage.download_file(asset_keys[aid], tmp_root / f"ref_vid_{aid}.mp4")
                    ref_png = self.stitcher.extract_first_frame(local_vid, tmp_root / f"ref_vid_{aid}.png")
                    ref_png_key = f"tmp/{job.job_id}/assets/{aid}_frame.png"
                    self.storage.upload_file(ref_png, ref_png_key, content_type="image/png")
                    asset_keys[aid] = ref_png_key
                    asset_kinds[aid] = "image"
                    temp_keys_to_cleanup.append(ref_png_key)
                    job.add_log(f"Extracted reference frame from video resource '{aid}' -> {ref_png_key}")

            # 2b. Compose dedicated opening keyframes while Flux stays warm in VRAM:
            #     - FLUX.1-Kontext when referencing 2+ images, OR 1 image + explicit keyframe_prompt
            #     - FLUX.1-Krea when 0 images + explicit keyframe_prompt (photorealistic Frame 0)
            composed_keyframes: dict[int, str] = {}
            for idx, clip in enumerate(plan.clips):
                uses_prev = idx > 0 and clip.use_previous_frame
                if uses_prev:
                    continue
                clip_refs = [
                    asset_keys[aid]
                    for aid in clip.asset_ids
                    if aid in asset_keys and asset_kinds.get(aid, "image") == "image"
                ]
                clip_refs = list(dict.fromkeys(clip_refs))

                wants_kontext = len(clip_refs) >= 2 or (len(clip_refs) == 1 and bool(clip.keyframe_prompt))
                wants_krea_still = len(clip_refs) == 0 and bool(clip.keyframe_prompt)
                if not (wants_kontext or wants_krea_still):
                    continue

                await report(f"Composing opening keyframe for clip {idx + 1}/{total_clips}", 33)
                kf_key = f"tmp/{job.job_id}/keyframes/clip_{idx:02d}.png"
                t_kf = time.monotonic()

                if wants_kontext:
                    if clip.keyframe_prompt:
                        kf_prompt = (
                            f"{plan.style_guide}\n\n{clip.keyframe_prompt}"
                            if plan.style_guide
                            else clip.keyframe_prompt
                        )
                    else:
                        kf_prompt = (
                            f"Photorealistic opening movie still frame combining the exact subjects, clothing, "
                            f"and setting from the reference images. "
                            f"{(plan.style_guide + ' ') if plan.style_guide else ''}"
                            f"Match this exact shot framing and opening moment: {clip.script[:900]}"
                        )
                    try:
                        out_kf = await self.providers.image.compose_keyframe(
                            prompt=kf_prompt,
                            reference_image_keys=clip_refs[:4],
                            aspect_ratio=plan.aspect_ratio,
                            output_key=kf_key,
                            seed=base_seed + 50 + idx,
                        )
                        kf_gpu = float(getattr(self.providers.image, "last_execution_seconds", 0.0))
                        total_gpu_seconds += kf_gpu
                        composed_keyframes[idx] = out_kf
                        temp_keys_to_cleanup.append(out_kf)
                        job.add_log(
                            f"Composed keyframe for clip {idx + 1} from {len(clip_refs[:4])} refs -> {out_kf} "
                            f"in {time.monotonic() - t_kf:.2f}s (gpu={kf_gpu:.2f}s)"
                        )
                    except Exception as kf_exc:
                        job.add_log(
                            f"Keyframe composition skipped for clip {idx + 1} (falling back to primary ref): {kf_exc}"
                        )
                elif wants_krea_still and clip.keyframe_prompt:
                    still_prompt = (
                        f"{plan.style_guide}\n\n{clip.keyframe_prompt}"
                        if plan.style_guide
                        else clip.keyframe_prompt
                    )
                    try:
                        out_kf = await self.providers.image.generate_image(
                            prompt=still_prompt,
                            aspect_ratio=plan.aspect_ratio,
                            output_key=kf_key,
                            seed=base_seed + 50 + idx,
                        )
                        kf_gpu = float(getattr(self.providers.image, "last_execution_seconds", 0.0))
                        total_gpu_seconds += kf_gpu
                        composed_keyframes[idx] = out_kf
                        temp_keys_to_cleanup.append(out_kf)
                        job.add_log(
                            f"Generated opening still for clip {idx + 1} -> {out_kf} "
                            f"in {time.monotonic() - t_kf:.2f}s (gpu={kf_gpu:.2f}s)"
                        )
                    except Exception as kf_exc:
                        job.add_log(
                            f"Opening still skipped for clip {idx + 1} (falling back to text-to-video): {kf_exc}"
                        )

            for idx, clip in enumerate(plan.clips):
                pct = 35 + int((idx / max(1, total_clips)) * 50)
                await report(
                    f"Generating clip {idx + 1}/{total_clips} ({clip.duration_seconds:.0f}s)",
                    pct,
                )

                # Pick ONE clean frame-0 anchor: composed keyframe > first image ref
                ref_keys: list[str] = []
                if idx in composed_keyframes:
                    ref_keys = [composed_keyframes[idx]]
                else:
                    for aid in clip.asset_ids:
                        if aid in asset_keys and asset_kinds.get(aid, "image") == "image":
                            key_val = asset_keys[aid]
                            if key_val not in ref_keys:
                                ref_keys.append(key_val)

                prev_frame_key: str | None = (
                    last_frame_key if (clip.use_previous_frame and last_frame_key) else None
                )

                # Combine Visual Style Guide + Audio/Voice Guide + Clip Script for LTX-2.5
                prompt_parts = [p for p in (plan.style_guide, plan.audio_guide, clip.script) if p]
                clip_prompt = "\n\n".join(prompt_parts)

                clip_audio_key = clip_audio_keys.get(idx)
                clip_key = f"tmp/{job.job_id}/clips/clip_{idx:02d}.mp4"
                job.add_log(
                    f"Submitting clip {idx + 1}/{total_clips} to video provider "
                    f"(duration={clip.duration_seconds}s, prev_frame={bool(prev_frame_key)}, "
                    f"keyframe={idx in composed_keyframes}, audio_locked={bool(clip_audio_key)}, refs={len(ref_keys)})"
                )
                t_clip = time.monotonic()
                out_key = await self.providers.video.generate_clip(
                    prompt=clip_prompt,
                    duration_seconds=clip.duration_seconds,
                    aspect_ratio=plan.aspect_ratio,
                    output_key=clip_key,
                    reference_image_keys=ref_keys,
                    previous_frame_key=prev_frame_key,
                    audio_key=clip_audio_key,
                    seed=base_seed + 100 + idx,
                )
                clip_gpu_sec = float(getattr(self.providers.video, "last_execution_seconds", 0.0))
                total_gpu_seconds += clip_gpu_sec
                temp_keys_to_cleanup.append(out_key)
                job.add_log(
                    f"Clip {idx + 1}/{total_clips} generated -> {out_key} "
                    f"in {time.monotonic() - t_clip:.2f}s (gpu={clip_gpu_sec:.2f}s)"
                )

                local_clip = self.storage.download_file(out_key, tmp_root / f"clip_{idx:02d}.mp4")
                clip_local_paths.append(local_clip)
                job.add_log(
                    f"Downloaded clip {idx + 1} locally ({local_clip.stat().st_size} bytes)"
                )

                # Extract last frame if the next clip needs continuity
                if idx + 1 < total_clips and plan.clips[idx + 1].use_previous_frame:
                    frame_local = self.stitcher.extract_last_frame(
                        local_clip, tmp_root / f"last_frame_{idx:02d}.png"
                    )
                    last_frame_key = f"tmp/{job.job_id}/frames/last_{idx:02d}.png"
                    self.storage.upload_file(frame_local, last_frame_key, content_type="image/png")
                    temp_keys_to_cleanup.append(last_frame_key)
                    job.add_log(f"Extracted & uploaded last frame from clip {idx + 1} -> {last_frame_key}")

            job.set_step("clips", "done")
            job.progress_percent = 85

            # 4. Stitch clips together
            job.set_step("stitch", "in_progress")
            await report("Joining clips into final video", 90)
            t_stitch = time.monotonic()
            final_local = self.stitcher.stitch_clips(clip_local_paths, tmp_root / "final.mp4")
            final_size = final_local.stat().st_size
            final_key = f"tmp/{job.job_id}/final.mp4"
            self.storage.upload_file(final_local, final_key, content_type="video/mp4")
            job.set_step("stitch", "done")
            job.add_log(
                f"Stitched {len(clip_local_paths)} clip(s) ({final_size} bytes) and uploaded -> {final_key} "
                f"in {time.monotonic() - t_stitch:.2f}s"
            )

        # 5. Clean up all intermediate files in R2 immediately to keep storage near 0
        self.storage.delete_objects(temp_keys_to_cleanup)
        job.add_log(f"Cleaned up {len(temp_keys_to_cleanup)} intermediate storage object(s)")

        # 6. Persist VideoRecord in MariaDB
        job.set_step("save", "in_progress")
        await report("Saving generation metadata", 96)
        elapsed = round(time.monotonic() - started_at, 2)
        total_length = round(sum(c.duration_seconds for c in plan.clips), 2)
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
