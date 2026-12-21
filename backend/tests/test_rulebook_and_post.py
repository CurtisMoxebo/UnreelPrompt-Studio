"""Regression tests for the Production Rulebook, soundscape synthesis, captions, and post-stitch filters."""

from __future__ import annotations

import wave
from pathlib import Path

from app.pipeline.audio_post import (
    ResolvedSfxCue,
    build_room_glue_filter,
    render_soundscape_wav,
    resolve_room_reverb_mode,
)
from app.pipeline.captions import (
    ClipCaptionInput,
    build_caption_segments,
    chunk_dialogue_for_captions,
    write_ass_subtitles,
)
from app.pipeline.ffmpeg_stitcher import FFmpegStitcher
from app.pipeline.rulebook import (
    SCRIPT_PLANNER_RULEBOOK,
    apply_image_rules,
    apply_tts_rules,
    apply_video_rules,
    validate_plan_rules,
)
from app.providers.base import ClipSpec
from app.providers.script_prompt import SCRIPT_SYSTEM_PROMPT, parse_script_plan
from app.strategies.base import ExecutionPlan


def test_rulebook_injected_into_script_planner_prompt() -> None:
    assert "MANDATORY PRODUCTION RULEBOOK" in SCRIPT_SYSTEM_PROMPT
    assert SCRIPT_PLANNER_RULEBOOK in SCRIPT_SYSTEM_PROMPT


def test_tts_rules_ground_urgent_female_voice_and_brisk_pace() -> None:
    out = apply_tts_rules(
        "30-year-old female airline flight attendant voice",
        "Urgent, alarmed, loud clear projection calling down a crowded aisle",
    )
    assert "mezzo-soprano" in out.lower()
    assert "never shrill" in out.lower()
    assert "conversational pace" in out.lower()

    # Slow intentional voice preserves slow intent without forcing brisk pace
    slow_out = apply_tts_rules("Warm baritone narrator", "Slow solemn whisper")
    assert "brisk conversational pace" not in slow_out.lower()


def test_image_and_video_rules_enforce_eyelines_and_living_acting() -> None:
    img_prompt = apply_image_rules("Two people seated on a plane")
    assert "physically coherent room geometry" in img_prompt.lower()
    assert "not posing or staring into the camera" in img_prompt.lower()

    kontext_prompt = apply_image_rules("Merge subjects", is_kontext=True, allow_camera_look=True)
    assert "zero collage seams" in kontext_prompt.lower()
    assert "not posing or staring" not in kontext_prompt.lower()

    vid_dialogue = apply_video_rules("Father talks to son", has_dialogue=True, allow_camera_look=False)
    assert "continuously alive" in vid_dialogue.lower()
    assert "never snapping or staring into the camera" in vid_dialogue.lower()
    assert "tight natural sync" in vid_dialogue.lower()
    assert "below chest level" in vid_dialogue.lower()

    vid_silent_cam = apply_video_rules("Son turns to lens", has_dialogue=False, allow_camera_look=True)
    assert "no character speaks" in vid_silent_cam.lower()
    assert "never snapping or staring into the camera" not in vid_silent_cam.lower()


def test_validate_plan_rules_flags_mixed_dialogue_camera_stare() -> None:
    plan = ExecutionPlan(
        title="Test",
        video_type="personalized_video",
        aspect_ratio="9:16",
        clips=[
            ClipSpec(
                index=0,
                script="Father talks and then son stares straight into the camera.",
                duration_seconds=6.0,
                dialogue="Go ahead and save him as a PDF.",
                allow_camera_look=False,
            ),
            ClipSpec(
                index=1,
                script="Father talks to son, never looking at the camera.",
                duration_seconds=4.0,
                dialogue="See what I mean?",
                allow_camera_look=False,
            ),
            ClipSpec(
                index=2,
                script="Silent reaction: son slowly turns to stare straight into the camera.",
                duration_seconds=3.0,
                dialogue=None,
                allow_camera_look=True,
            ),
        ],
    )
    warnings = validate_plan_rules(plan)
    assert len(warnings) == 1
    assert "Clip 1" in warnings[0]


def test_soundscape_wav_synthesis_and_room_glue(tmp_path: Path) -> None:
    out_wav = tmp_path / "cabin.wav"
    res = render_soundscape_wav(
        out_wav,
        total_duration_seconds=2.5,
        ambient_sound="airplane_cabin",
        ambient_volume_db=-40.5,
        sfx_cues=[
            ResolvedSfxCue(start_seconds=0.05, kind="airplane_chime", volume_db=-17.0),
            ResolvedSfxCue(start_seconds=0.1, kind="cabin_commotion", volume_db=-32.0, duration_seconds=2.0),
        ],
    )
    assert res == out_wav
    assert out_wav.exists()
    with wave.open(str(out_wav), "rb") as w:
        assert w.getnchannels() == 2
        assert w.getframerate() == 24000
        assert abs((w.getnframes() / w.getframerate()) - 2.5) < 0.01

    assert render_soundscape_wav(tmp_path / "none.wav", total_duration_seconds=2.0, ambient_sound="none") is None
    assert resolve_room_reverb_mode("auto", "airplane_cabin") == "cabin"
    assert resolve_room_reverb_mode("auto", "office") == "room"
    assert build_room_glue_filter("cabin") is not None
    assert build_room_glue_filter("none") is None


def test_captions_chunking_and_ass_generation(tmp_path: Path) -> None:
    chunks = chunk_dialogue_for_captions("Well stand up then! Go save him... as a P.D.F.")
    assert any("P.D.F." in c for c in chunks)
    assert all(len(c) <= 26 for c in chunks)

    segments = build_caption_segments(
        [
            ClipCaptionInput(
                clip_start_seconds=0.0,
                clip_duration_seconds=5.0,
                lead_in_seconds=0.15,
                speech_duration_seconds=3.5,
                dialogue="Excuse me! Is there a doctor on board?",
            ),
            ClipCaptionInput(
                clip_start_seconds=5.0,
                clip_duration_seconds=4.5,
                lead_in_seconds=0.15,
                speech_duration_seconds=3.0,
                dialogue="Go save him as a P.D.F.",
            ),
        ]
    )
    assert len(segments) >= 4
    assert segments[0].start >= 0.14
    assert segments[-1].end <= 9.5

    ass_file = write_ass_subtitles(segments, tmp_path / "captions.ass", aspect_ratio="9:16")
    assert ass_file is not None and ass_file.exists()
    text = ass_file.read_text(encoding="utf-8")
    assert "PlayResX: 1080" in text
    assert "PlayResY: 1920" in text
    assert "DejaVu Sans" in text
    assert "P.D.F." in text


def test_stitch_filter_with_soundscape_room_glue_and_captions(tmp_path: Path) -> None:
    stitcher = FFmpegStitcher()
    ass_path = tmp_path / "caps.ass"
    ass_path.write_text("[Script Info]\n", encoding="utf-8")

    fg = stitcher._build_locked_concat_filter(
        [5.0, 6.0, 3.0],
        has_soundscape=True,
        room_reverb_mode="cabin",
        subtitle_ass_path=ass_path,
        total_duration=14.0,
    )
    assert "ass='" in fg
    assert "aecho=0.8:0.8:17|31" in fg
    assert "[3:a]aresample=48000" in fg
    assert "[a_voice][a_bed]amix=inputs=2:duration=first:normalize=0" in fg
    assert "atrim=0:14.000000" in fg
    assert "aresample=48000[aout]" in fg


def test_parse_script_plan_reads_new_audio_and_caption_fields() -> None:
    raw = """
    {
      "title": "Plane Joke",
      "style_guide": "35mm candid",
      "audio_guide": "Locked voice",
      "ambient_sound": "airplane_cabin",
      "captions": true,
      "voice_cast": {"dad": {"voice_description": "Warm 56-year-old baritone", "language": "English"}},
      "sfx_cues": [{"clip_index": 0, "offset_seconds": 0.05, "kind": "airplane_chime", "volume_db": -17}],
      "assets": [],
      "clips": [
        {
          "index": 0,
          "script": "Dad speaks to son",
          "speaker": "dad",
          "dialogue": "Save him as a PDF.",
          "duration_seconds": 4,
          "use_previous_frame": false,
          "allow_camera_look": false
        }
      ]
    }
    """
    plan = parse_script_plan(raw, 10, 30)
    assert plan.ambient_sound == "airplane_cabin"
    assert plan.captions is True
    assert "dad" in plan.voice_cast
    assert len(plan.sfx_cues) == 1
    assert plan.sfx_cues[0].kind == "airplane_chime"
    assert plan.clips[0].dialogue == "Save him as a PDF."
