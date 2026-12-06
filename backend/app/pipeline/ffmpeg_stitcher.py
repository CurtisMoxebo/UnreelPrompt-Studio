"""FFmpeg utilities for last-frame extraction and multi-scene video+audio stitching."""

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

    def stitch_scenes(self, scene_paths: list[Path], output_path: Path) -> Path:
        if not scene_paths:
            raise ValueError("Cannot stitch an empty list of scenes")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        if len(scene_paths) == 1:
            shutil.copyfile(scene_paths[0], output_path)
            return output_path

        if self._has_ffmpeg():
            list_file = output_path.parent / "concat_list.txt"
            list_file.write_text(
                "\n".join(f"file '{p.resolve().as_posix()}'" for p in scene_paths),
                encoding="utf-8",
            )
            cmd = [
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
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(output_path),
            ]
            result = subprocess.run(cmd, capture_output=True)
            if result.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0:
                logger.info("FFmpeg stitched %d scenes -> %s", len(scene_paths), output_path.name)
                return output_path
            logger.warning(
                "FFmpeg concat failed (rc=%s): %s",
                result.returncode,
                result.stderr.decode("utf-8", errors="ignore")[-400:],
            )

        # Fallback for mock placeholder clips in dev/test
        with output_path.open("wb") as out_fh:
            for p in scene_paths:
                out_fh.write(p.read_bytes())
        return output_path
