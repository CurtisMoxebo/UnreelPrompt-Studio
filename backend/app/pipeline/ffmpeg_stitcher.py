"""FFmpeg utilities for frame extraction, TTS silence trimming, and A/V-sync-locked stitching."""

from __future__ import annotations

import logging
import shutil
import subprocess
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
        """Strip dead leading/trailing silence AND cap excessive internal TTS pauses (>0.35s -> 0.22s)."""
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        if self._has_ffmpeg():
            af = (
                "silenceremove=start_periods=1:start_silence=0.02:start_threshold=-45dB"
                ":stop_periods=-1:stop_duration=0.28:stop_threshold=-38dB:stop_silence=0.0,"
                "areverse,"
                "silenceremove=start_periods=1:start_silence=0.04:start_threshold=-45dB,"
                "areverse"
            )
            cmd = [
                self.ffmpeg_bin,
                "-y",
                "-i",
                str(input_wav),
                "-af",
                af,
                "-c:a",
                "pcm_s16le",
                str(output_wav),
            ]
            result = subprocess.run(cmd, capture_output=True)
            if result.returncode == 0 and output_wav.exists() and output_wav.stat().st_size > 44:
                trimmed_dur = self.probe_audio_duration(output_wav)
                if trimmed_dur is not None and trimmed_dur >= 0.35:
                    logger.info(
                        "Trimmed TTS silence %s -> %s (duration=%.2fs)",
                        input_wav.name,
                        output_wav.name,
                        trimmed_dur,
                    )
                    return output_wav, trimmed_dur
        shutil.copyfile(input_wav, output_wav)
        return output_wav, None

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
