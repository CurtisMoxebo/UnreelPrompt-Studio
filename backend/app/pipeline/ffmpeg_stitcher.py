"""FFmpeg utilities for frame extraction and A/V-sync-locked multi-clip stitching."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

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

    def _probe_video_duration(self, video_path: Path) -> float | None:
        """Return the exact video stream duration in seconds via ffprobe."""
        if not self._has_ffprobe():
            return None
        cmd = [
            self.ffprobe_bin,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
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
        # Fallback for mock placeholder clips in dev/test
        output_image_path.write_bytes(TINY_PNG)
        return output_image_path

    def pad_audio_to_duration(
        self,
        input_wav: Path,
        output_wav: Path,
        *,
        lead_in_seconds: float,
        target_duration_seconds: float,
    ) -> Path:
        """Pad TTS audio with clean lead-in silence and trailing hold to exact clip duration."""
        output_wav.parent.mkdir(parents=True, exist_ok=True)
        if self._has_ffmpeg():
            delay_ms = max(0, int(round(lead_in_seconds * 1000)))
            filters = []
            if delay_ms > 0:
                filters.append(f"adelay={delay_ms}|{delay_ms}")
            filters.extend(
                [
                    "aresample=48000",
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

    def _build_locked_concat_filter(self, durations: list[float | None]) -> str:
        """Build an A/V-locked FFmpeg filter_complex with zero cumulative sync drift.

        Each clip's audio is resampled to 48 kHz stereo and padded/trimmed to match its exact
        video duration before interleaved `concat=n=N:v=1:a=1`, with non-overlapping 10ms
        micro-fades at boundaries so joins are click-free without shortening the audio timeline.
        """
        count = len(durations)
        parts: list[str] = []
        concat_inputs: list[str] = []

        for i, dur in enumerate(durations):
            parts.append(f"[{i}:v]setpts=PTS-STARTPTS[v{i}]")
            audio_chain = [
                f"[{i}:a]aresample=48000",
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

        parts.append(f"{''.join(concat_inputs)}concat=n={count}:v=1:a=1[v_cat][a_cat]")
        # Center-crop 1088x1920 -> exact 1080x1920 (9:16) or 1920x1088 -> 1920x1080 (16:9) for social platforms
        parts.append(
            "[v_cat]crop='if(gt(iw,ih),min(iw,1920),min(iw,1080))':'if(gt(iw,ih),min(ih,1080),min(ih,1920))'[vout]"
        )
        # Normalize loudness, then resample explicitly back to 48 kHz (loudnorm defaults to 96/192 kHz)
        parts.append("[a_cat]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]")
        return ";".join(parts)

    def stitch_clips(self, clip_paths: list[Path], output_path: Path) -> Path:
        if not clip_paths:
            raise ValueError("Cannot stitch an empty list of clips")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if len(clip_paths) == 1:
            if self._has_ffmpeg():
                cmd_single = [
                    self.ffmpeg_bin,
                    "-y",
                    "-i",
                    str(clip_paths[0].resolve()),
                    "-vf",
                    "crop='if(gt(iw,ih),min(iw,1920),min(iw,1080))':'if(gt(iw,ih),min(ih,1080),min(ih,1920))'",
                    "-af",
                    "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000",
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
                res = subprocess.run(cmd_single, capture_output=True)
                if res.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0:
                    return output_path
            shutil.copyfile(clip_paths[0], output_path)
            return output_path

        if self._has_ffmpeg():
            durations = [self._probe_video_duration(p) for p in clip_paths]
            filter_graph = self._build_locked_concat_filter(durations)

            # Primary A/V-locked stitch: CRF 18 H.264 + 48 kHz 192k AAC + per-clip duration lock
            cmd_polished = [self.ffmpeg_bin, "-y"]
            for p in clip_paths:
                cmd_polished.extend(["-i", str(p.resolve())])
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
                    "FFmpeg stitched %d clips with A/V-locked concat (CRF 18, 48kHz AAC) -> %s",
                    len(clip_paths),
                    output_path.name,
                )
                return output_path

            logger.warning(
                "FFmpeg A/V-locked stitch failed (rc=%s), falling back to concat demuxer: %s",
                result.returncode,
                result.stderr.decode("utf-8", errors="ignore")[-300:],
            )

            # Fallback: concat demuxer with CRF 18 H.264 (handles clips without audio streams)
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
        with output_path.open("wb") as out_fh:
            for p in clip_paths:
                out_fh.write(p.read_bytes())
        return output_path
