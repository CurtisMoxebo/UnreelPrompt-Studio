"""FFmpeg utilities for frame extraction, TTS silence trimming, and A/V-sync-locked stitching."""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import wave
from pathlib import Path

from app.pipeline.audio_post import build_room_glue_filter
from app.pipeline.captions import escape_ffmpeg_filter_path
from app.providers.mock_providers import TINY_PNG

logger = logging.getLogger("unreel.ffmpeg")


class FFmpegStitcher:
    def __init__(self, ffmpeg_bin: str = "ffmpeg", ffprobe_bin: str = "ffprobe") -> None:
        self.ffmpeg_bin = ffmpeg_bin
        self.ffprobe_bin = ffprobe_bin

    def _has_ffmpeg(self) -> bool:
        return shutil.which(self.ffmpeg_bin) is not None

    def _has_ffprobe(self) -> bool:
        return shutil.which(self.ffprobe_bin) is not None

    def _probe_stream_duration(self, media_path: Path, stream_selector: str) -> float | None:
        if not self._has_ffprobe():
            return None
        cmd = [
            self.ffprobe_bin,
            "-v",
            "error",
            "-select_streams",
            stream_selector,
            "-show_entries",
            "stream=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode == 0:
            raw = result.stdout.strip()
            try:
                val = float(raw)
                if val > 0:
                    return val
            except ValueError:
                pass
        return None

    def _probe_video_duration(self, video_path: Path) -> float | None:
        """Return the exact video stream duration in seconds via ffprobe."""
        return self._probe_stream_duration(video_path, "v:0")

    def probe_video_duration(self, video_path: Path) -> float | None:
        return self._probe_video_duration(video_path)

    def probe_audio_duration(self, audio_path: Path) -> float | None:
        return self._probe_stream_duration(audio_path, "a:0")

    def extract_first_frame(self, video_path: Path, output_image_path: Path) -> Path:
        """Extract the opening frame of a video resource so it can guide Kontext/LTX-2.5."""
        output_image_path.parent.mkdir(parents=True, exist_ok=True)
        if self._has_ffmpeg():
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                str(output_image_path),
            ]
            result = subprocess.run(cmd, capture_output=True)
            if result.returncode == 0 and output_image_path.exists() and output_image_path.stat().st_size > 0:
                logger.info("Extracted reference frame from %s -> %s", video_path.name, output_image_path.name)
                return output_image_path
            logger.warning(
                "FFmpeg first-frame extraction failed (rc=%s): %s",
                result.returncode,
                result.stderr.decode("utf-8", errors="ignore")[-400:],
            )
        output_image_path.write_bytes(TINY_PNG)
        return output_image_path

    def extract_last_frame(self, video_path: Path, output_image_path: Path) -> Path:
        output_image_path.parent.mkdir(parents=True, exist_ok=True)
        if self._has_ffmpeg():
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-sseof",
                "-0.1",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                str(output_image_path),
            ]
            result = subprocess.run(cmd, capture_output=True)
            if result.returncode == 0 and output_image_path.exists() and output_image_path.stat().st_size > 0:
                logger.info("Extracted last frame from %s -> %s", video_path.name, output_image_path.name)
                return output_image_path
            logger.warning(
                "FFmpeg last-frame extraction failed (rc=%s): %s",
                result.returncode,
                result.stderr.decode("utf-8", errors="ignore")[-400:],
            )
        output_image_path.write_bytes(TINY_PNG)
        return output_image_path

    def generate_silent_wav(
        self,
        output_wav: Path,
        *,
        duration_seconds: float,
        sample_rate: int = 48000,
    ) -> Path:
        """Create a clean silent stereo PCM WAV so silent beats freeze LTX-2.5 audio cleanly."""
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        num_frames = max(1, int(round(duration_seconds * sample_rate)))
        with wave.open(str(output_wav), "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(sample_rate)
            w.writeframes(bytes(num_frames * 4))
        return output_wav

    def trim_tts_silence(self, input_wav: Path, output_wav: Path) -> tuple[Path, float | None]:
        """Deterministically trim dead leading/trailing silence and compress only excessive (>0.48s) internal gaps.

        Uses zero-dependency stdlib (`wave` + `array` + `math`) RMS energy analysis instead of FFmpeg's
        `silenceremove` filter (which has a known state-machine bug when combining start_periods +
        stop_periods=-1 that can silently chop off entire sentences or trailing syllables).
        """
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        try:
            import array
            import math

            src_wav = input_wav
            pcm_tmp: Path | None = None
            try:
                with wave.open(str(src_wav), "rb") as w:
                    n_channels = w.getnchannels()
                    sampwidth = w.getsampwidth()
                    sr = w.getframerate()
                    raw_bytes = w.readframes(w.getnframes())
            except Exception:
                # Decode non-PCM WAVs (e.g. float32) to standard PCM16 first
                if not self._has_ffmpeg():
                    raise
                pcm_tmp = output_wav.with_suffix(".pcm16.wav")
                res = subprocess.run(
                    [self.ffmpeg_bin, "-y", "-i", str(input_wav), "-c:a", "pcm_s16le", str(pcm_tmp)],
                    capture_output=True,
                )
                if res.returncode != 0 or not pcm_tmp.exists():
                    raise RuntimeError("FFmpeg PCM16 decode failed")
                with wave.open(str(pcm_tmp), "rb") as w:
                    n_channels = w.getnchannels()
                    sampwidth = w.getsampwidth()
                    sr = w.getframerate()
                    raw_bytes = w.readframes(w.getnframes())
            finally:
                if pcm_tmp is not None and pcm_tmp.exists():
                    pcm_tmp.unlink(missing_ok=True)

            if sampwidth != 2 or sr <= 0 or n_channels <= 0 or not raw_bytes:
                raise ValueError("Unsupported WAV format for RMS trimmer")

            samples = array.array("h")
            samples.frombytes(raw_bytes)
            if sys.byteorder != "little":
                samples.byteswap()

            total_frames = len(samples) // n_channels
            if total_frames < max(1, int(0.35 * sr)):
                shutil.copyfile(input_wav, output_wav)
                return output_wav, float(total_frames) / float(sr)

            win_frames = max(1, sr // 100)  # 10ms RMS windows
            n_win = total_frames // win_frames
            if n_win < 10:
                shutil.copyfile(input_wav, output_wav)
                return output_wav, float(total_frames) / float(sr)

            inv_scale = 1.0 / 32768.0
            win_stride = win_frames * n_channels
            db: list[float] = []
            for wi in range(n_win):
                base = wi * win_stride
                chunk = samples[base : base + win_stride]
                if n_channels == 1:
                    sq = sum((s * inv_scale) ** 2 for s in chunk)
                else:
                    sq = 0.0
                    for fi in range(0, win_stride, n_channels):
                        m = sum(chunk[fi : fi + n_channels]) / float(n_channels) * inv_scale
                        sq += m * m
                rms = math.sqrt((sq / float(win_frames)) + 1e-12)
                db.append(20.0 * math.log10(rms))

            # Gain-invariant thresholds relative to the clip's own speech level (95th-percentile frame dBFS)
            # so quiet voice-clone samples (e.g. -40 dBFS peak) NEVER have real speech mistaken for silence!
            sorted_db = sorted(db)
            ref_db = sorted_db[min(len(sorted_db) - 1, int(0.95 * len(sorted_db)))]
            if ref_db <= -85.0:
                shutil.copyfile(input_wav, output_wav)
                return output_wav, float(total_frames) / float(sr)

            edge_thresh_db = ref_db - 30.0
            gap_thresh_db = ref_db - 32.0

            # 1. Trim ONLY dead leading & trailing silence (< ref_db - 30 dB) with generous pre/post-roll
            #    so initial consonants and soft trailing syllables NEVER get clipped.
            active_idx = [i for i, v in enumerate(db) if v > edge_thresh_db]
            if not active_idx:
                shutil.copyfile(input_wav, output_wav)
                return output_wav, float(total_frames) / float(sr)

            pre_roll_w = 3   # 30ms before first speech
            post_roll_w = 8  # 80ms after last speech
            start_w = max(0, active_idx[0] - pre_roll_w)
            end_w = min(n_win, active_idx[-1] + 1 + post_roll_w)

            # 2. Compress ONLY genuinely long internal dead silences (>0.50s strictly below ref_db - 32 dB)
            #    down to 0.26s (130ms tail + 130ms lead) with a smooth 10ms crossfade.
            max_pause_w = 50  # 0.50s
            keep_side_w = 13  # 0.13s each side -> 0.26s pause
            silent_mask = [v < gap_thresh_db for v in db]

            ranges: list[tuple[int, int]] = []
            seg_start = start_w
            wi = start_w
            while wi < end_w:
                if silent_mask[wi]:
                    run_start = wi
                    while wi < end_w and silent_mask[wi]:
                        wi += 1
                    if (wi - run_start) > max_pause_w and run_start > start_w and wi < end_w:
                        keep_end = run_start + keep_side_w
                        if keep_end > seg_start:
                            ranges.append((seg_start * win_frames, keep_end * win_frames))
                        seg_start = wi - keep_side_w
                else:
                    wi += 1
            end_frame = total_frames if end_w >= n_win else end_w * win_frames
            if end_frame > seg_start * win_frames:
                ranges.append((seg_start * win_frames, end_frame))

            edge_start_f = start_w * win_frames
            edge_only_frames = end_frame - edge_start_f

            if len(ranges) == 1:
                s0, s1 = ranges[0]
                out_samples = array.array("h", samples[s0 * n_channels : s1 * n_channels])
            elif len(ranges) > 1:
                xfade_f = min(max(1, sr // 100), 240)  # ~10ms smooth crossfade
                s0, s1 = ranges[0]
                out_samples = array.array("h", samples[s0 * n_channels : s1 * n_channels])
                for nxt_s, nxt_e in ranges[1:]:
                    nxt_chunk = samples[nxt_s * n_channels : nxt_e * n_channels]
                    cur_f = len(out_samples) // n_channels
                    nxt_f = len(nxt_chunk) // n_channels
                    n_ov = min(xfade_f, cur_f // 2, nxt_f // 2)
                    if n_ov > 4:
                        ov_base = (cur_f - n_ov) * n_channels
                        for k in range(n_ov):
                            alpha = float(k) / float(n_ov - 1)
                            inv_a = 1.0 - alpha
                            for ch in range(n_channels):
                                idx_a = ov_base + k * n_channels + ch
                                idx_b = k * n_channels + ch
                                val = int(round(out_samples[idx_a] * inv_a + nxt_chunk[idx_b] * alpha))
                                out_samples[idx_a] = max(-32768, min(32767, val))
                        out_samples.extend(nxt_chunk[n_ov * n_channels :])
                    else:
                        out_samples.extend(nxt_chunk)
            else:
                out_samples = array.array("h", samples[edge_start_f * n_channels : end_frame * n_channels])

            trimmed_frames = len(out_samples) // n_channels
            trimmed_dur = float(trimmed_frames) / float(sr)
            edge_only_dur = float(edge_only_frames) / float(sr)
            # Hard speech-retention guardrail: never lose active speech
            if trimmed_dur < max(0.35, 0.55 * edge_only_dur):
                logger.warning(
                    "RMS trimmer guard tripped for %s (trimmed=%.2fs vs edge=%.2fs); keeping edge-trimmed audio",
                    input_wav.name,
                    trimmed_dur,
                    edge_only_dur,
                )
                out_samples = array.array("h", samples[edge_start_f * n_channels : end_frame * n_channels])
                trimmed_dur = edge_only_dur

            if sys.byteorder != "little":
                out_samples.byteswap()
            with wave.open(str(output_wav), "wb") as w_out:
                w_out.setnchannels(n_channels)
                w_out.setsampwidth(2)
                w_out.setframerate(sr)
                w_out.writeframes(out_samples.tobytes())

            logger.info(
                "Trimmed TTS silence %s -> %s (orig=%.2fs -> trimmed=%.2fs)",
                input_wav.name,
                output_wav.name,
                float(total_frames) / float(sr),
                trimmed_dur,
            )
            return output_wav, trimmed_dur
        except Exception as exc:
            logger.warning("RMS TTS silence trimmer fallback for %s: %s", input_wav.name, exc)
            shutil.copyfile(input_wav, output_wav)
            return output_wav, self.probe_audio_duration(output_wav)

    def pad_audio_to_duration(
        self,
        input_wav: Path,
        output_wav: Path,
        *,
        lead_in_seconds: float,
        target_duration_seconds: float,
        mic_distance: str = "close",
    ) -> Path:
        """Pad TTS audio with clean lead-in silence, optional acoustic distance EQ, and exact clip duration."""
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        if self._has_ffmpeg():
            delay_ms = max(0, int(round(lead_in_seconds * 1000)))
            # Normalize speech loudness first so VoiceDesign and VoiceClone clips match across cuts
            filters: list[str] = ["loudnorm=I=-18:TP=-1.5:LRA=11", "aresample=48000"]
            dist = (mic_distance or "close").strip().lower()
            if dist == "mid":
                filters.append("highpass=f=150,lowpass=f=7200,aecho=0.85:0.8:23|41:0.15|0.07,volume=-1.5dB")
            elif dist == "far":
                filters.append("highpass=f=220,lowpass=f=5400,aecho=0.8:0.8:28|52:0.22|0.11,volume=-3.0dB")
            if delay_ms > 0:
                filters.append(f"adelay={delay_ms}|{delay_ms}")
            filters.extend(
                [
                    "aformat=sample_fmts=s16:channel_layouts=stereo",
                    "apad",
                    f"atrim=0:{target_duration_seconds:.6f}",
                ]
            )
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-i",
                str(input_wav),
                "-af",
                ",".join(filters),
                "-c:a",
                "pcm_s16le",
                str(output_wav),
            ]
            result = subprocess.run(cmd, capture_output=True)
            if result.returncode == 0 and output_wav.exists() and output_wav.stat().st_size > 0:
                logger.info(
                    "Padded TTS audio %s -> %s (lead_in=%.2fs, target=%.2fs)",
                    input_wav.name,
                    output_wav.name,
                    lead_in_seconds,
                    target_duration_seconds,
                )
                return output_wav
            logger.warning(
                "FFmpeg audio padding failed (rc=%s), copying raw WAV: %s",
                result.returncode,
                result.stderr.decode("utf-8", errors="ignore")[-300:],
            )
        shutil.copyfile(input_wav, output_wav)
        return output_wav

    def prepare_background_audio(
        self,
        input_audio: Path,
        output_wav: Path,
        *,
        start_seconds: float,
        target_duration_seconds: float,
        volume_db: float = -8.0,
    ) -> Path | None:
        """Seek, loop if needed, level-adjust, and fade a custom background music track to exact length."""
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        if not self._has_ffmpeg() or not input_audio.exists():
            return None
        fade_out_st = max(0.0, target_duration_seconds - 0.55)
        af = (
            f"aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"atrim=0:{target_duration_seconds:.6f},asetpts=PTS-STARTPTS,"
            f"volume={volume_db:.2f}dB,"
            f"afade=t=in:st=0:d=0.15,afade=t=out:st={fade_out_st:.6f}:d=0.55"
        )
        cmd = [
            self.ffmpeg_bin,
            "-y",
            "-stream_loop",
            "-1",
            "-ss",
            f"{max(0.0, start_seconds):.3f}",
            "-i",
            str(input_audio.resolve()),
            "-t",
            f"{target_duration_seconds + 0.25:.6f}",
            "-vn",
            "-af",
            af,
            "-c:a",
            "pcm_s16le",
            str(output_wav),
        ]
        result = subprocess.run(cmd, capture_output=True)
        if result.returncode == 0 and output_wav.exists() and output_wav.stat().st_size > 44:
            logger.info(
                "Prepared background audio %s (start=%.2fs, dur=%.2fs, vol=%.1fdB)",
                input_audio.name,
                start_seconds,
                target_duration_seconds,
                volume_db,
            )
            return output_wav
        logger.warning(
            "Background audio preparation failed (rc=%s): %s",
            result.returncode,
            result.stderr.decode("utf-8", errors="ignore")[-300:],
        )
        return None

    def _build_locked_concat_filter(
        self,
        durations: list[float | None],
        *,
        has_soundscape: bool = False,
        room_reverb_mode: str = "none",
        subtitle_ass_path: Path | None = None,
        total_duration: float | None = None,
        audio_input_indices: list[int] | None = None,
        extra_bed_input_indices: list[int] | None = None,
    ) -> str:
        """Build an A/V-locked FFmpeg filter_complex with optional overrides, music/soundscapes, and captions.

        Each clip's audio is resampled to 48 kHz stereo and padded/trimmed to match its exact
        video duration before interleaved `concat=n=N:v=1:a=1`, with non-overlapping 10ms
        micro-fades at boundaries so joins are click-free without shortening the audio timeline.
        """
        count = len(durations)
        parts: list[str] = []
        concat_inputs: list[str] = []

        for i, dur in enumerate(durations):
            parts.append(f"[{i}:v]setpts=PTS-STARTPTS[v{i}]")
            a_in = audio_input_indices[i] if (audio_input_indices and i < len(audio_input_indices)) else i
            audio_chain = [
                f"[{a_in}:a]aresample=48000",
                "aformat=sample_fmts=fltp:channel_layouts=stereo",
            ]
            if dur is not None and dur > 0.05:
                fade_out_start = max(0.0, dur - 0.01)
                audio_chain.extend(
                    [
                        "apad",
                        f"atrim=0:{dur:.6f}",
                        "asetpts=PTS-STARTPTS",
                        "afade=t=in:st=0:d=0.01",
                        f"afade=t=out:st={fade_out_start:.6f}:d=0.01",
                    ]
                )
            else:
                audio_chain.append("asetpts=PTS-STARTPTS")
            parts.append(",".join(audio_chain) + f"[a{i}]")
            concat_inputs.append(f"[v{i}][a{i}]")

        if count > 1:
            parts.append(f"{''.join(concat_inputs)}concat=n={count}:v=1:a=1[v_cat][a_cat]")
            v_src = "[v_cat]"
            a_src = "[a_cat]"
        else:
            v_src = "[v0]"
            a_src = "[a0]"

        # Center-crop 1088x1920 -> exact 1080x1920 (9:16) or 1920x1088 -> 1920x1080 (16:9)
        crop_expr = "crop='if(gt(iw,ih),min(iw,1920),min(iw,1080))':'if(gt(iw,ih),min(ih,1080),min(ih,1920))'"
        if subtitle_ass_path is not None:
            escaped_ass = escape_ffmpeg_filter_path(subtitle_ass_path)
            parts.append(f"{v_src}{crop_expr},ass='{escaped_ass}'[vout]")
        else:
            parts.append(f"{v_src}{crop_expr}[vout]")

        bed_indices = list(extra_bed_input_indices or [])
        if has_soundscape and not bed_indices:
            bed_indices = [count]

        reverb_filter = build_room_glue_filter(room_reverb_mode)
        if not bed_indices and not reverb_filter:
            # Normalize loudness, then resample explicitly back to 48 kHz (loudnorm defaults to 96/192 kHz)
            parts.append(f"{a_src}loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]")
            return ";".join(parts)

        # Normalize dialogue/narration before optional room glue and music/ambient mixing
        parts.append(
            f"{a_src}loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[a_norm]"
        )
        if reverb_filter:
            parts.append("[a_norm]asplit=2[a_dry][a_wet_in]")
            parts.append(f"[a_wet_in]{reverb_filter}[a_wet]")
            parts.append("[a_dry][a_wet]amix=inputs=2:duration=first:normalize=0[a_voice]")
        else:
            parts.append("[a_norm]anull[a_voice]")

        trim_tail = ""
        if total_duration is not None and total_duration > 0.25:
            fade_st = max(0.0, total_duration - 0.14)
            trim_tail = f",atrim=0:{total_duration:.6f},afade=t=out:st={fade_st:.6f}:d=0.14"

        if bed_indices:
            mix_labels = ["[a_voice]"]
            for b_i, inp_idx in enumerate(bed_indices):
                lbl = "a_bed" if len(bed_indices) == 1 else f"a_bed{b_i}"
                parts.append(
                    f"[{inp_idx}:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo[{lbl}]"
                )
                mix_labels.append(f"[{lbl}]")
            parts.append(
                f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0{trim_tail},"
                "alimiter=limit=0.95:attack=5:release=50,aresample=48000[aout]"
            )
        else:
            parts.append(
                f"[a_voice]alimiter=limit=0.95:attack=5:release=50{trim_tail},aresample=48000[aout]"
            )

        return ";".join(parts)

    def stitch_clips(
        self,
        clip_paths: list[Path],
        output_path: Path,
        *,
        soundscape_wav: Path | None = None,
        background_audio_wav: Path | None = None,
        clip_audio_overrides: dict[int, Path] | None = None,
        room_reverb_mode: str = "none",
        subtitle_ass_path: Path | None = None,
    ) -> Path:
        if not clip_paths:
            raise ValueError("Cannot stitch an empty list of clips")
        output_path.parent.mkdir(parents=True, exist_ok=True)

        has_soundscape = soundscape_wav is not None and soundscape_wav.exists()
        has_bg_music = background_audio_wav is not None and background_audio_wav.exists()
        has_subs = subtitle_ass_path is not None and subtitle_ass_path.exists()
        overrides = clip_audio_overrides or {}

        if self._has_ffmpeg():
            durations = [self._probe_video_duration(p) for p in clip_paths]
            known_durs = [d for d in durations if d is not None]
            total_dur = sum(known_durs) if len(known_durs) == len(durations) else None

            cmd_polished = [self.ffmpeg_bin, "-y"]
            for p in clip_paths:
                cmd_polished.extend(["-i", str(p.resolve())])

            next_inp = len(clip_paths)
            audio_input_indices: list[int] = []
            for idx in range(len(clip_paths)):
                ov = overrides.get(idx)
                if ov is not None and ov.exists():
                    cmd_polished.extend(["-i", str(ov.resolve())])
                    audio_input_indices.append(next_inp)
                    next_inp += 1
                else:
                    audio_input_indices.append(idx)

            bed_indices: list[int] = []
            if has_soundscape and soundscape_wav is not None:
                cmd_polished.extend(["-i", str(soundscape_wav.resolve())])
                bed_indices.append(next_inp)
                next_inp += 1
            if has_bg_music and background_audio_wav is not None:
                cmd_polished.extend(["-i", str(background_audio_wav.resolve())])
                bed_indices.append(next_inp)
                next_inp += 1

            filter_graph = self._build_locked_concat_filter(
                durations,
                has_soundscape=bool(bed_indices),
                room_reverb_mode=room_reverb_mode,
                subtitle_ass_path=subtitle_ass_path if has_subs else None,
                total_duration=total_dur,
                audio_input_indices=audio_input_indices,
                extra_bed_input_indices=bed_indices,
            )

            cmd_polished.extend(
                [
                    "-filter_complex",
                    filter_graph,
                    "-map",
                    "[vout]",
                    "-map",
                    "[aout]",
                    "-c:v",
                    "libx264",
                    "-crf",
                    "18",
                    "-preset",
                    "medium",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    "-b:a",
                    "192k",
                    "-movflags",
                    "+faststart",
                    str(output_path),
                ]
            )
            result = subprocess.run(cmd_polished, capture_output=True)
            if result.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0:
                logger.info(
                    "FFmpeg stitched %d clip(s) (CRF 18, 48kHz AAC, soundscape=%s, bg_music=%s, reverb=%s, captions=%s) -> %s",
                    len(clip_paths),
                    has_soundscape,
                    has_bg_music,
                    room_reverb_mode,
                    has_subs,
                    output_path.name,
                )
                return output_path

            logger.warning(
                "FFmpeg A/V-locked stitch failed (rc=%s), falling back to concat demuxer: %s",
                result.returncode,
                result.stderr.decode("utf-8", errors="ignore")[-400:],
            )

            # Fallback: concat demuxer with CRF 18 H.264 (handles clips without audio streams)
            if len(clip_paths) == 1:
                shutil.copyfile(clip_paths[0], output_path)
                return output_path
            list_file = output_path.parent / "concat_list.txt"
            list_file.write_text(
                "\n".join(f"file '{p.resolve().as_posix()}'" for p in clip_paths),
                encoding="utf-8",
            )
            cmd_fallback = [
                self.ffmpeg_bin,
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(list_file),
                "-c:v",
                "libx264",
                "-crf",
                "18",
                "-preset",
                "medium",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-ar",
                "48000",
                "-ac",
                "2",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(output_path),
            ]
            result = subprocess.run(cmd_fallback, capture_output=True)
            if result.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0:
                logger.info("FFmpeg stitched %d clips (concat fallback) -> %s", len(clip_paths), output_path.name)
                return output_path
            logger.warning(
                "FFmpeg concat fallback failed (rc=%s): %s",
                result.returncode,
                result.stderr.decode("utf-8", errors="ignore")[-400:],
            )

        # Fallback for mock placeholder clips in dev/test
        if len(clip_paths) == 1:
            shutil.copyfile(clip_paths[0], output_path)
            return output_path
        with output_path.open("wb") as out_fh:
            for p in clip_paths:
                out_fh.write(p.read_bytes())
        return output_path
