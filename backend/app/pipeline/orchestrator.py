"""End-to-end video generation orchestrator executed sequentially by SingleUserQueueManager."""

from __future__ import annotations

import tempfile
import time
import zlib
from pathlib import Path
from typing import Callable

from sqlalchemy.orm import Session, sessionmaker

from app.db.models import VideoRecord
from app.pipeline.audio_post import ResolvedSfxCue, render_soundscape_wav, resolve_room_reverb_mode
from app.pipeline.captions import ClipCaptionInput, build_caption_segments, write_ass_subtitles
from app.pipeline.ffmpeg_stitcher import FFmpegStitcher
from app.pipeline.queue_manager import GenerationJob
from app.pipeline.rulebook import (
    LTX_NEGATIVE_PROMPT,
    apply_image_rules,
    apply_tts_rules,
    apply_video_rules,
    resolve_previous_frame_strength,
    validate_plan_rules,
)
from app.pipeline.schemas import VideoGenerationRequest, build_video_plan
from app.providers.registry import ProviderBundle
from app.storage.r2 import StorageProvider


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

    async def preview_keyframes(
        self,
        *,
        payload: VideoGenerationRequest,
        user_id: str,
    ) -> list[dict[str, object]]:
        """Generate only reference assets and opening keyframes for fast visual QA (~$0.03)."""
        import base64
        import uuid

        plan = build_video_plan(payload)
        preview_id = f"preview-{uuid.uuid4().hex[:10]}"
        base_seed = (
            plan.seed
            if plan.seed is not None
            else (zlib.crc32(preview_id.encode("utf-8")) % 100000) + 1000
        )
        temp_keys: list[str] = []
        asset_keys: dict[str, str] = dict(plan.preexisting_assets)
        asset_kinds: dict[str, str] = dict(plan.preexisting_asset_kinds)
        results: list[dict[str, object]] = []

        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                tmp_root = Path(tmpdir)
                for idx, asset in enumerate(plan.assets_to_generate):
                    key = f"tmp/{preview_id}/assets/{asset.asset_id}.png"
                    raw_prompt = f"{plan.style_guide}\n\n{asset.prompt}" if plan.style_guide else asset.prompt
                    out_key = await self.providers.image.generate_image(
                        prompt=apply_image_rules(raw_prompt, is_kontext=False, visual_style=plan.visual_style),
                        aspect_ratio=plan.aspect_ratio,
                        output_key=key,
                        seed=base_seed + idx,
                    )
                    asset_keys[asset.asset_id] = out_key
                    asset_kinds[asset.asset_id] = "image"
                    temp_keys.append(out_key)

                for idx, clip in enumerate(plan.clips):
                    if idx > 0 and clip.use_previous_frame:
                        continue
                    clip_refs = list(
                        dict.fromkeys(
                            asset_keys[aid]
                            for aid in clip.asset_ids
                            if aid in asset_keys and asset_kinds.get(aid, "image") == "image"
                        )
                    )
                    wants_kontext = len(clip_refs) >= 2 or (len(clip_refs) == 1 and bool(clip.keyframe_prompt))
                    wants_krea_still = len(clip_refs) == 0 and bool(clip.keyframe_prompt)
                    if not (wants_kontext or wants_krea_still):
                        continue

                    kf_key = f"tmp/{preview_id}/keyframes/clip_{idx:02d}.png"
                    if wants_kontext:
                        raw_kf = (
                            f"{plan.style_guide}\n\n{clip.keyframe_prompt}"
                            if (plan.style_guide and clip.keyframe_prompt)
                            else (clip.keyframe_prompt or clip.script[:900])
                        )
                        out_kf = await self.providers.image.compose_keyframe(
                            prompt=apply_image_rules(
                                raw_kf,
                                is_kontext=True,
                                allow_camera_look=clip.allow_camera_look,
                                visual_style=plan.visual_style,
                            ),
                            reference_image_keys=clip_refs[:4],
                            aspect_ratio=plan.aspect_ratio,
                            output_key=kf_key,
                            seed=base_seed + 50 + idx,
                        )
                    else:
                        raw_kf = (
                            f"{plan.style_guide}\n\n{clip.keyframe_prompt}"
                            if plan.style_guide
                            else (clip.keyframe_prompt or "")
                        )
                        out_kf = await self.providers.image.generate_image(
                            prompt=apply_image_rules(
                                raw_kf,
                                is_kontext=False,
                                allow_camera_look=clip.allow_camera_look,
                                visual_style=plan.visual_style,
                            ),
                            aspect_ratio=plan.aspect_ratio,
                            output_key=kf_key,
                            seed=base_seed + 50 + idx,
                        )

                    gpu_sec = float(getattr(self.providers.image, "last_execution_seconds", 0.0))
                    temp_keys.append(out_kf)
                    local_png = self.storage.download_file(out_kf, tmp_root / f"clip_{idx:02d}.png")
                    results.append(
                        {
                            "clip_index": idx,
                            "filename": f"clip_{idx:02d}.png",
                            "gpu_seconds": round(gpu_sec, 2),
                            "png_base64": base64.b64encode(local_png.read_bytes()).decode("ascii"),
                        }
                    )
        finally:
            if temp_keys:
                self.storage.delete_objects(temp_keys)

        return results

    async def run_job(self, job: GenerationJob) -> None:
        started_at = time.monotonic()
        validated = VideoGenerationRequest.model_validate(job.payload)
        job.add_log("Validated video generation payload")

        async def report(stage: str, pct: int) -> None:
            job.stage = stage
            job.progress_percent = pct
            job.add_log(f"[{pct}%] {stage}")

        # 1. Plan
        job.set_step("script", "in_progress")
        t_plan = time.monotonic()
        await report("Preparing clips and resources", 10)
        plan = build_video_plan(validated)
        job.title = plan.title
        job.set_step("script", "done")
        job.progress_percent = 15
        job.add_log(
            f"Plan ready in {time.monotonic() - t_plan:.2f}s: title={plan.title!r}, "
            f"aspect={plan.aspect_ratio}, assets_to_generate={len(plan.assets_to_generate)}, "
            f"preexisting_assets={len(plan.preexisting_assets)}, clips={len(plan.clips)}, "
            f"ambient={plan.ambient_sound}, captions={plan.captions}"
        )
        for c in plan.clips:
            preview = c.script[:90].replace("\n", " ")
            job.add_log(
                f"  Clip {c.index + 1}: {c.duration_seconds}s | prev_frame={c.use_previous_frame} | "
                f"assets={c.asset_ids} | {preview!r}"
            )
        for rule_warn in validate_plan_rules(plan):
            job.add_log(rule_warn)

        temp_keys_to_cleanup: list[str] = []
        asset_keys: dict[str, str] = dict(plan.preexisting_assets)
        asset_kinds: dict[str, str] = dict(plan.preexisting_asset_kinds)
        total_gpu_seconds = 0.0
        base_seed = (
            plan.seed
            if plan.seed is not None
            else (zlib.crc32(job.job_id.encode("utf-8")) % 100000) + 1000
        )

        clip_audio_keys: dict[int, str] = {}
        clip_audio_overrides: dict[int, Path] = {}
        clip_local_wavs: dict[int, Path] = {}
        clip_speech_durations: dict[int, float] = {}

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)

            # 1b. Audio-First TTS stage (Qwen3-TTS) — runs BEFORE ComfyUI loads Flux/LTX so zero VRAM conflict!
            clips_with_dialogue = [c for c in plan.clips if c.dialogue]
            if clips_with_dialogue and self.providers.tts is not None:
                speaker_anchors: dict[str, tuple[str, str]] = {}
                for vid, vp in plan.voice_cast.items():
                    if vp.ref_audio_key:
                        speaker_anchors[vid] = (vp.ref_audio_key, vp.ref_text or "")

                for c_idx, clip in enumerate(clips_with_dialogue):
                    await report(
                        f"Generating locked voice audio {c_idx + 1}/{len(clips_with_dialogue)}",
                        12 + int(((c_idx + 1) / max(1, len(clips_with_dialogue))) * 5),
                    )
                    speaker_id = clip.speaker or f"speaker_{clip.index}"
                    vp = plan.voice_cast.get(speaker_id)
                    language = vp.language if vp else "English"
                    base_desc = vp.voice_description if vp else ""
                    instruct = apply_tts_rules(base_desc, clip.voice_instruct or "")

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

                    local_raw = self.storage.download_file(
                        audio_res.object_key, tmp_root / f"raw_{clip.index:02d}.wav"
                    )
                    local_trimmed, trimmed_dur = self.stitcher.trim_tts_silence(
                        local_raw, tmp_root / f"trimmed_{clip.index:02d}.wav"
                    )
                    true_speech_dur = trimmed_dur if trimmed_dur is not None else audio_res.duration_seconds
                    clip_speech_durations[clip.index] = true_speech_dur

                    # Fit spoken clip tightly to lead_in + trimmed speech + tail (capped at 10.0s LTX max)
                    needed_dur = round(
                        min(10.0, max(2.5, clip.lead_in_seconds + true_speech_dur + clip.tail_seconds)),
                        2,
                    )
                    clip.duration_seconds = needed_dur

                    local_padded = self.stitcher.pad_audio_to_duration(
                        local_trimmed,
                        tmp_root / f"padded_{clip.index:02d}.wav",
                        lead_in_seconds=clip.lead_in_seconds,
                        target_duration_seconds=clip.duration_seconds,
                        mic_distance=clip.mic_distance,
                    )
                    clip_local_wavs[clip.index] = local_padded
                    if clip.offscreen_narration:
                        # Off-screen narration: feed frozen SILENT WAV to LTX-2.5 so on-screen characters
                        # never flap their lips to the narrator, then mux real narration WAV during FFmpeg stitch!
                        silent_wav = self.stitcher.generate_silent_wav(
                            tmp_root / f"narr_silent_{clip.index:02d}.wav",
                            duration_seconds=clip.duration_seconds,
                        )
                        silent_key = f"tmp/{job.job_id}/audio/clip_{clip.index:02d}_silent.wav"
                        self.storage.upload_file(silent_wav, silent_key, content_type="audio/wav")
                        temp_keys_to_cleanup.append(silent_key)
                        clip_audio_keys[clip.index] = silent_key
                        clip_audio_overrides[clip.index] = local_padded
                    else:
                        padded_key = f"tmp/{job.job_id}/audio/clip_{clip.index:02d}.wav"
                        self.storage.upload_file(local_padded, padded_key, content_type="audio/wav")
                        temp_keys_to_cleanup.append(padded_key)
                        clip_audio_keys[clip.index] = padded_key

                    mode = "voice_clone" if ref_audio_key else "voice_design"
                    job.add_log(
                        f"Generated TTS audio for clip {clip.index + 1} (speaker={speaker_id}, mode={mode}, "
                        f"speech={true_speech_dur:.2f}s -> clip={clip.duration_seconds:.2f}s) "
                        f"in {time.monotonic() - t_tts:.2f}s (gpu={tts_gpu_sec:.2f}s)"
                    )

                # For any silent reaction/beat clip inside an Audio-First video, provide a clean silent
                # frozen WAV so LTX-2.5 keeps every character's mouth shut and adds no stray audio noise.
                for clip in plan.clips:
                    if clip.index not in clip_audio_keys:
                        silent_wav = self.stitcher.generate_silent_wav(
                            tmp_root / f"silent_{clip.index:02d}.wav",
                            duration_seconds=clip.duration_seconds,
                        )
                        silent_key = f"tmp/{job.job_id}/audio/clip_{clip.index:02d}_silent.wav"
                        self.storage.upload_file(silent_wav, silent_key, content_type="audio/wav")
                        temp_keys_to_cleanup.append(silent_key)
                        clip_audio_keys[clip.index] = silent_key
                        job.add_log(
                            f"Prepared frozen silent WAV for clip {clip.index + 1} ({clip.duration_seconds:.2f}s silent beat)"
                        )

            # 2. Generate reference images (characters, locations, prompt resources)
            job.set_step("assets", "in_progress")
            total_assets = len(plan.assets_to_generate)
            for idx, asset in enumerate(plan.assets_to_generate):
                pct = 15 + int(((idx + 1) / max(1, total_assets)) * 20)
                await report(f"Generating reference image {idx + 1}/{total_assets} ({asset.kind})", pct)
                key = f"tmp/{job.job_id}/assets/{asset.asset_id}.png"
                t_img = time.monotonic()
                raw_asset_prompt = (
                    f"{plan.style_guide}\n\n{asset.prompt}" if plan.style_guide else asset.prompt
                )
                asset_prompt = apply_image_rules(raw_asset_prompt, is_kontext=False, visual_style=plan.visual_style)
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

            # 3. Generate each clip (<= 10s), carrying last frame forward AND preserving reference guides
            job.set_step("clips", "in_progress")
            total_clips = len(plan.clips)
            clip_local_paths: list[Path] = []
            last_frame_key: str | None = None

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
                        raw_kf_prompt = (
                            f"{plan.style_guide}\n\n{clip.keyframe_prompt}"
                            if plan.style_guide
                            else clip.keyframe_prompt
                        )
                    else:
                        raw_kf_prompt = (
                            f"Photorealistic opening movie still frame combining the exact subjects, clothing, "
                            f"and setting from the reference images. "
                            f"{(plan.style_guide + ' ') if plan.style_guide else ''}"
                            f"Match this exact shot framing and opening moment: {clip.script[:900]}"
                        )
                    kf_prompt = apply_image_rules(
                        raw_kf_prompt,
                        is_kontext=True,
                        allow_camera_look=clip.allow_camera_look,
                        visual_style=plan.visual_style,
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
                    raw_still_prompt = (
                        f"{plan.style_guide}\n\n{clip.keyframe_prompt}"
                        if plan.style_guide
                        else clip.keyframe_prompt
                    )
                    still_prompt = apply_image_rules(
                        raw_still_prompt,
                        is_kontext=False,
                        allow_camera_look=clip.allow_camera_look,
                        visual_style=plan.visual_style,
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
                    f"Generating clip {idx + 1}/{total_clips} ({clip.duration_seconds:.1f}s)",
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
                prev_clip = plan.clips[idx - 1] if idx > 0 else None
                speaker_switched = bool(
                    prev_frame_key
                    and clip.dialogue
                    and not clip.offscreen_narration
                    and prev_clip is not None
                    and prev_clip.speaker != clip.speaker
                )
                prev_strength = (
                    resolve_previous_frame_strength(speaker_switched=speaker_switched)
                    if prev_frame_key
                    else None
                )

                # Combine Visual Style Guide + Audio/Voice Guide + Clip Script + Rulebook Guardrails
                prompt_parts = [p for p in (plan.style_guide, plan.audio_guide, clip.script) if p]
                clip_prompt = apply_video_rules(
                    "\n\n".join(prompt_parts),
                    has_dialogue=bool(clip.dialogue),
                    allow_camera_look=clip.allow_camera_look,
                    speaker_switched=speaker_switched,
                    visual_style=plan.visual_style,
                    offscreen_narration=clip.offscreen_narration,
                )

                clip_audio_key = clip_audio_keys.get(idx)
                clip_key = f"tmp/{job.job_id}/clips/clip_{idx:02d}.mp4"
                job.add_log(
                    f"Submitting clip {idx + 1}/{total_clips} to video provider "
                    f"(duration={clip.duration_seconds}s, prev_frame={bool(prev_frame_key)}, "
                    f"prev_strength={prev_strength}, speaker_switch={speaker_switched}, "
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
                    previous_frame_strength=prev_strength,
                    audio_key=clip_audio_key,
                    negative_prompt=LTX_NEGATIVE_PROMPT,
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

            # 4. Post-production soundscape, viral captions & final A/V-locked stitch
            job.set_step("stitch", "in_progress")
            await report("Mixing soundscape, captions, and stitching final video", 90)
            t_stitch = time.monotonic()

            probed_durs: list[float] = []
            clip_starts: list[float] = []
            cursor = 0.0
            for idx, local_clip in enumerate(clip_local_paths):
                clip_starts.append(cursor)
                dur = self.stitcher.probe_video_duration(local_clip) or plan.clips[idx].duration_seconds
                probed_durs.append(dur)
                cursor += dur
            total_timeline_sec = cursor

            # 4a. General ambient soundscape + timestamped SFX cues
            resolved_cues: list[ResolvedSfxCue] = []
            for cue in plan.sfx_cues:
                if 0 <= cue.clip_index < len(clip_starts):
                    resolved_cues.append(
                        ResolvedSfxCue(
                            start_seconds=clip_starts[cue.clip_index] + cue.offset_seconds,
                            kind=cue.kind,
                            volume_db=cue.volume_db,
                            duration_seconds=cue.duration_seconds,
                        )
                    )
            soundscape_wav: Path | None = None
            if self.stitcher._has_ffmpeg() and (plan.ambient_sound != "none" or resolved_cues):
                soundscape_wav = render_soundscape_wav(
                    tmp_root / "soundscape.wav",
                    total_duration_seconds=total_timeline_sec,
                    ambient_sound=plan.ambient_sound,
                    ambient_volume_db=plan.ambient_volume_db,
                    sfx_cues=resolved_cues,
                    seed=base_seed + 500,
                )
            background_audio_wav: Path | None = None
            if self.stitcher._has_ffmpeg() and plan.background_audio_key:
                raw_bg = self.storage.download_file(
                    plan.background_audio_key,
                    tmp_root / f"bg_raw{Path(plan.background_audio_key).suffix or '.wav'}",
                )
                background_audio_wav = self.stitcher.prepare_background_audio(
                    raw_bg,
                    tmp_root / "bg_music.wav",
                    start_seconds=plan.background_audio_start_seconds,
                    target_duration_seconds=total_timeline_sec,
                    volume_db=plan.background_audio_volume_db,
                )

            reverb_mode = resolve_room_reverb_mode(plan.room_reverb, plan.ambient_sound)

            # 4b. Envelope-aligned burned-in viral captions
            ass_path: Path | None = None
            if plan.captions and any(c.dialogue for c in plan.clips):
                cap_inputs = [
                    ClipCaptionInput(
                        clip_start_seconds=clip_starts[idx],
                        clip_duration_seconds=probed_durs[idx],
                        lead_in_seconds=clip.lead_in_seconds,
                        speech_duration_seconds=clip_speech_durations.get(idx),
                        dialogue=clip.dialogue or "",
                        wav_path=clip_local_wavs.get(idx),
                    )
                    for idx, clip in enumerate(plan.clips)
                    if clip.dialogue
                ]
                cap_segments = build_caption_segments(cap_inputs)
                ass_path = write_ass_subtitles(
                    cap_segments,
                    tmp_root / "captions.ass",
                    aspect_ratio=plan.aspect_ratio,
                )

            final_local = self.stitcher.stitch_clips(
                clip_local_paths,
                tmp_root / "final.mp4",
                soundscape_wav=soundscape_wav,
                background_audio_wav=background_audio_wav,
                clip_audio_overrides=clip_audio_overrides or None,
                room_reverb_mode=reverb_mode,
                subtitle_ass_path=ass_path,
            )
            final_size = final_local.stat().st_size
            final_key = f"tmp/{job.job_id}/final.mp4"
            self.storage.upload_file(final_local, final_key, content_type="video/mp4")
            job.set_step("stitch", "done")
            job.add_log(
                f"Stitched {len(clip_local_paths)} clip(s) ({final_size} bytes, style={plan.visual_style}, "
                f"ambient={plan.ambient_sound}, bg_music={background_audio_wav is not None}, "
                f"reverb={reverb_mode}, sfx={len(resolved_cues)}, captions={ass_path is not None}) "
                f"and uploaded -> {final_key} in {time.monotonic() - t_stitch:.2f}s"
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
                video_type="video",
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
