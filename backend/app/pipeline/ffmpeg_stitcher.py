"""FFmpeg utilities for frame extraction and high-quality multi-clip video+audio stitching."""

from __future__ import annotations

import logging
import shutil
import subprocess
from pathlib import Path

from app.providers.mock_providers import TINY_PNG

logger = logging.getLogger("unreel.ffmpeg")


class FFmpegStitcher:
    def __init__(self, ffmpeg_bin: str = "ffmpeg") -> None:
        self.ffmpeg_bin = ffmpeg_bin

    def _has_ffmpeg(self) -> bool:
        return shutil.which(self.ffmpeg_bin) is not None

    def extract_first_frame(self, video_path: Path, output_image_path: Path) -> Path:
        """Extract the opening frame of a video resource so it can guide LTX-2.5."""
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

    def _build_crossfade_filter(self, count: int) -> str:
        """Build FFmpeg filter_complex with seamless video concat, 30ms audio crossfades, and loudnorm."""
        v_inputs = "".join(f"[{i}:v]" for i in range(count))
        parts = [f"{v_inputs}concat=n={count}:v=1:a=0[vout]"]

        # Chain 30ms audio crossfades across consecutive clips to eliminate clicks at joins
        prev_a = "[0:a]"
        for i in range(1, count):
            next_a = f"[{i}:a]"
            out_a = f"[a_cf_{i}]"
            parts.append(f"{prev_a}{next_a}acrossfade=d=0.03:c1=tri:c2=tri{out_a}")
            prev_a = out_a
        parts.append(f"{prev_a}loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
        return ";".join(parts)

    def stitch_clips(self, clip_paths: list[Path], output_path: Path) -> Path:
        if not clip_paths:
            raise ValueError("Cannot stitch an empty list of clips")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if len(clip_paths) == 1:
            shutil.copyfile(clip_paths[0], output_path)
            return output_path

        if self._has_ffmpeg():
            # Primary high-quality stitch: CRF 18 H.264 + 192k AAC + 30ms audio crossfade + loudnorm
            cmd_polished = [self.ffmpeg_bin, "-y"]
            for p in clip_paths:
                cmd_polished.extend(["-i", str(p.resolve())])
            cmd_polished.extend(
                [
                    "-filter_complex",
                    self._build_crossfade_filter(len(clip_paths)),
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
                    "FFmpeg stitched %d clips with CRF 18 + audio crossfade/loudnorm -> %s",
                    len(clip_paths),
                    output_path.name,
                )
                return output_path

            logger.warning(
                "FFmpeg polished stitch failed (rc=%s), falling back to concat demuxer: %s",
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
