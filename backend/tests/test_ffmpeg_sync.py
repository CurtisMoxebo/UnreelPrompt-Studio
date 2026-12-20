"""Regression tests verifying A/V-locked FFmpeg stitching prevents cumulative audio drift."""

from __future__ import annotations

from app.pipeline.ffmpeg_stitcher import FFmpegStitcher


def test_locked_concat_filter_preserves_av_alignment_and_48khz() -> None:
    stitcher = FFmpegStitcher()
    fg = stitcher._build_locked_concat_filter([6.041667, 7.041667, 7.041667])

    # Must NEVER use acrossfade (which shortens audio relative to video)
    assert "acrossfade" not in fg

    # Must pad & trim each clip's audio to its exact video duration before interleaved concat
    assert "apad,atrim=0:6.041667" in fg
    assert "apad,atrim=0:7.041667" in fg
    assert "[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[v_cat][a_cat]" in fg
    assert "crop='if(gt(iw,ih),min(iw,1920),min(iw,1080))':'if(gt(iw,ih),min(ih,1080),min(ih,1920))'[vout]" in fg

    # Must explicitly resample back to 48 kHz after loudnorm
    assert "loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]" in fg
