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
    TimedWord,
    build_caption_segments,
    chunk_dialogue_for_captions,
    project_whisper_timestamps_to_script,
    write_ass_subtitles,
)
from app.pipeline.ffmpeg_stitcher import FFmpegStitcher
from app.pipeline.rulebook import (
    DIRECTOR_RULEBOOK,
    SCRIPT_PLANNER_RULEBOOK,
    apply_image_rules,
    apply_tts_rules,
    apply_video_rules,
    resolve_previous_frame_strength,
    validate_plan_rules,
)
from app.pipeline.schemas import VideoPlan
from app.providers.base import ClipSpec


def test_rulebook_contains_core_guardrails() -> None:
    assert "MANDATORY GENERAL PRODUCTION RULEBOOK" in DIRECTOR_RULEBOOK
    assert DIRECTOR_RULEBOOK == SCRIPT_PLANNER_RULEBOOK
    assert "EYE-LINE" in DIRECTOR_RULEBOOK
    assert "VOICE CASTING" in DIRECTOR_RULEBOOK


def test_tts_rules_ground_urgent_female_voice_and_brisk_pace() -> None:
    out = apply_tts_rules(
        "30-year-old female airline flight attendant, deep-chested voice",
        "Breathless, urgent, alarmed, loud clear projection calling down a crowded aisle",
    )
    assert "breathless" not in out.lower()
    assert "deep-chested" not in out.lower()
    assert "unmistakably feminine" in out.lower()
    assert "never male-sounding" in out.lower()
    assert "never shrill" in out.lower()
    assert "conversational pace" in out.lower()

    # Slow intentional voice preserves slow intent without forcing brisk pace
    slow_out = apply_tts_rules("Warm baritone narrator", "Slow solemn whisper")
    assert "brisk conversational pace" not in slow_out.lower()


def test_image_and_video_rules_enforce_eyelines_and_living_acting() -> None:
    img_prompt = apply_image_rules("Two people seated on a plane")
    assert "physically accurate room" in img_prompt.lower()
    assert "no character faces directly at the camera" in img_prompt.lower()

    kontext_prompt = apply_image_rules("Merge subjects", is_kontext=True, allow_camera_look=True)
    assert "zero collage seams" in kontext_prompt.lower()
    assert "no character faces directly at the camera" not in kontext_prompt.lower()

    vid_dialogue = apply_video_rules(
        "Father talks to son",
        has_dialogue=True,
        allow_camera_look=False,
        speaker_switched=True,
    )
    assert "remains subtly alive" in vid_dialogue.lower()
    assert "no character ever faces directly toward the camera" in vid_dialogue.lower()
    assert "in tight sync" in vid_dialogue.lower()
    assert "never keeping their mouth sealed shut" in vid_dialogue.lower()
    assert "below chest level" in vid_dialogue.lower()
    assert resolve_previous_frame_strength(speaker_switched=True) == 0.78
    assert resolve_previous_frame_strength(speaker_switched=False) == 0.92

    vid_crisis = apply_video_rules("Flight attendant calls out during a medical emergency", has_dialogue=True)
    assert "never smiling" in vid_crisis.lower()

    vid_silent_in_world = apply_video_rules("Son drops his head in defeat", has_dialogue=False, allow_camera_look=False)
    assert "no character speaks" in vid_silent_in_world.lower()
    assert "restrained expression" in vid_silent_in_world.lower()
    assert "no character ever faces directly toward the camera" in vid_silent_in_world.lower()

    vid_silent_cam = apply_video_rules("Vlogger turns to lens", has_dialogue=False, allow_camera_look=True)
    assert "no character speaks" in vid_silent_cam.lower()
    assert "single designated reacting character" in vid_silent_cam.lower()
    assert "no character ever faces directly toward the camera" not in vid_silent_cam.lower()

    # Anime visual style + offscreen narration must NOT inject 35mm live-action or lip-sync rules
    anime_img = apply_image_rules("Boy sleeping in moonlit anime bedroom", visual_style="anime")
    assert "2d japanese anime" in anime_img.lower()
    assert "35mm live-action" not in anime_img.lower()

    anime_vid = apply_video_rules(
        "Boy glows with electric cyan energy in bed",
        has_dialogue=True,
        visual_style="anime",
        offscreen_narration=True,
    )
    assert "theatrical 2d japanese anime animation" in anime_vid.lower()
    assert "voice-over narration scene" in anime_vid.lower()
    assert "in tight sync with every syllable" not in anime_vid.lower()

    # Stylized 3D (e.g. blocky Minecraft/Roblox style) must NOT inject 35mm live-action or 2D anime rules
    stylized_img = apply_image_rules("Blocky 3D town street under AI tower", visual_style="stylized")
    assert "high-production stylized 3d" in stylized_img.lower()
    assert "35mm live-action" not in stylized_img.lower()
    assert "2d japanese anime" not in stylized_img.lower()

    stylized_vid = apply_video_rules(
        "Blocky character walks down the street as drone hovers",
        has_dialogue=True,
        visual_style="stylized",
        offscreen_narration=True,
    )
    assert "high-production stylized 3d animated" in stylized_vid.lower()
    assert "never freezing into a static still poster" in stylized_vid.lower()
    assert "voice-over narration scene" in stylized_vid.lower()
    assert "below chest level" not in stylized_vid.lower()


def test_validate_plan_rules_flags_mixed_dialogue_camera_stare() -> None:
    plan = VideoPlan(
        title="Test",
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

    # Long consecutive use_previous_frame chains (>3 handoffs) also trigger a general warning
    long_chain = VideoPlan(
        title="Long Chain",
        aspect_ratio="9:16",
        clips=[
            ClipSpec(index=i, script="Continuing shot", duration_seconds=3.0, use_previous_frame=(i > 0))
            for i in range(5)
        ],
    )
    chain_warnings = validate_plan_rules(long_chain)
    assert any("consecutive use_previous_frame" in w for w in chain_warnings)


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
    chunks = chunk_dialogue_for_captions("Well stand up then! Go ahead and save him as a P.D.F.")
    assert any("P.D.F." in c for c in chunks)
    # Never strand dangling articles/verbs at the end of a caption card
    assert not any(c.lower().endswith((" the", " a", " save")) for c in chunks)
    assert all(len(c) <= 28 for c in chunks)

    son_chunks = chunk_dialogue_for_captions("Dad, seriously? This is NOT the time! Someone literally needs help right now!")
    assert son_chunks[0] == "Dad, seriously?"
    assert "This is NOT the time!" in son_chunks
    assert not any(c in ("This", "They're") for c in son_chunks)
    assert not any(c.lower().endswith(" the") for c in son_chunks)

    dad_chunks = chunk_dialogue_for_captions(
        "See? They're calling for a doctor—not a software engineer. Nobody on this plane is begging for Python."
    )
    assert not any(c == "They're" for c in dad_chunks)

    # Verify Whisper word-timestamp projection preserves exact script spelling & acronyms (P.D.F.)
    projected = project_whisper_timestamps_to_script(
        ["Go", "save", "him", "as", "a", "P.D.F."],
        [
            TimedWord("go", 0.50, 0.70),
            TimedWord("save", 0.72, 0.98),
            TimedWord("him", 1.00, 1.18),
            TimedWord("as", 1.30, 1.45),
            TimedWord("a", 1.46, 1.54),
            TimedWord("p", 1.56, 1.72),
            TimedWord("d", 1.74, 1.90),
            TimedWord("f", 1.92, 2.20),
        ],
        clip_duration=3.0,
    )
    assert [w.text for w in projected] == ["Go", "save", "him", "as", "a", "P.D.F."]
    assert abs(projected[-1].start - 1.56) < 0.01
    assert abs(projected[-1].end - 2.20) < 0.01

    # Missing leading Whisper tokens must NEVER create overlapping timestamps with matched trailing words
    partial_proj = project_whisper_timestamps_to_script(
        ["And", "me?", "I", "was", "the", "clumsiest", "kid", "alive!", "Everyone", "called", "me", "Trip."],
        [
            TimedWord("everyone", 0.30, 0.70),
            TimedWord("called", 0.72, 1.00),
            TimedWord("me", 1.02, 1.15),
            TimedWord("trip", 1.16, 1.50),
        ],
        clip_duration=2.0,
    )
    for a, b in zip(partial_proj, partial_proj[1:]):
        assert a.start <= a.end <= b.start + 1e-6

    # Short sentence ("Dad, seriously?") must NEVER split into a 1-word blink card on a brief pause
    from app.pipeline.captions import _group_tokens_into_cards

    grouped = _group_tokens_into_cards(["Dad,", "seriously?", "This", "is", "NOT", "the", "time!"], pause_after_indices={0})
    assert grouped[0] == [0, 1]  # "Dad, seriously?" stays unified!

    # Verify acoustic speech-island alignment skips mid-sentence silence cleanly
    import math
    import struct

    wav_path = tmp_path / "two_islands.wav"
    sr = 16000
    samples: list[int] = []
    # 0.2s silence + 0.8s speech island 1 + 0.5s pause + 0.9s speech island 2 + 0.2s silence
    samples.extend([0] * int(0.2 * sr))
    samples.extend(int(12000 * math.sin(2 * math.pi * 440 * i / sr)) for i in range(int(0.8 * sr)))
    samples.extend([0] * int(0.5 * sr))
    samples.extend(int(12000 * math.sin(2 * math.pi * 440 * i / sr)) for i in range(int(0.9 * sr)))
    samples.extend([0] * int(0.2 * sr))
    with wave.open(str(wav_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))

    island_segs = build_caption_segments(
        [
            ClipCaptionInput(
                clip_start_seconds=0.0,
                clip_duration_seconds=2.6,
                lead_in_seconds=0.2,
                speech_duration_seconds=2.2,
                dialogue="First sentence! Second sentence!",
                wav_path=wav_path,
            )
        ]
    )
    assert len(island_segs) == 2
    assert 0.15 <= island_segs[0].start <= 0.25 and island_segs[0].end <= 1.15
    assert 1.45 <= island_segs[1].start <= 1.55 and island_segs[1].end >= 2.35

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

    # Offscreen narration overrides + background music bed
    fg_narr = stitcher._build_locked_concat_filter(
        [4.0, 5.0],
        has_soundscape=True,
        room_reverb_mode="none",
        total_duration=9.0,
        audio_input_indices=[2, 3],
        extra_bed_input_indices=[4],
    )
    assert "[2:a]aresample=48000" in fg_narr
    assert "[3:a]aresample=48000" in fg_narr
    assert "[4:a]aresample=48000" in fg_narr
    assert "[a_voice][a_bed]amix=inputs=2:duration=first:normalize=0" in fg_narr


def test_pure_python_trim_tts_silence_preserves_multi_sentence_speech(tmp_path: Path) -> None:
    """Multi-sentence WAVs with natural pauses must NEVER drop sentences or clip trailing syllables."""
    import math
    import struct

    sr = 24000
    samples: list[int] = []
    # 0.40s dead lead + 1.00s sent1 + 0.35s natural pause + 1.00s sent2 + 0.90s long dead pause + 1.00s sent3 + 0.50s dead tail
    # Total raw = 5.15s; speech = 3.00s; natural pause = 0.35s kept; 0.90s long pause -> ~0.24s; pre/post roll ~0.10s
    # Expected trimmed ~= 3.00 + 0.35 + 0.24 + 0.10 = ~3.69s (well above 3.4s, well below 4.1s)
    samples.extend([0] * int(0.40 * sr))
    samples.extend(int(14000 * math.sin(2 * math.pi * 220 * i / sr)) for i in range(int(1.00 * sr)))
    samples.extend([0] * int(0.35 * sr))
    samples.extend(int(14000 * math.sin(2 * math.pi * 330 * i / sr)) for i in range(int(1.00 * sr)))
    samples.extend([0] * int(0.90 * sr))
    samples.extend(int(14000 * math.sin(2 * math.pi * 440 * i / sr)) for i in range(int(1.00 * sr)))
    samples.extend([0] * int(0.50 * sr))

    raw_wav = tmp_path / "multi_sent.wav"
    out_wav = tmp_path / "multi_sent_trimmed.wav"
    with wave.open(str(raw_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(struct.pack(f"<{len(samples)}h", *samples))

    stitcher = FFmpegStitcher()
    res_path, trimmed_dur = stitcher.trim_tts_silence(raw_wav, out_wav)
    assert res_path == out_wav and out_wav.exists()
    assert trimmed_dur is not None
    assert 3.45 <= trimmed_dur <= 4.00, f"Unexpected trimmed duration: {trimmed_dur:.2f}s"

    # Also test a very quiet (-42 dBFS peak) voice-clone WAV: relative thresholds must preserve ALL speech!
    quiet_samples: list[int] = []
    quiet_samples.extend([0] * int(0.30 * sr))
    quiet_samples.extend(int(260 * math.sin(2 * math.pi * 220 * i / sr)) for i in range(int(1.20 * sr)))
    quiet_samples.extend([0] * int(0.35 * sr))
    quiet_samples.extend(int(180 * math.sin(2 * math.pi * 330 * i / sr)) for i in range(int(1.20 * sr)))
    quiet_samples.extend([0] * int(0.30 * sr))
    quiet_wav = tmp_path / "quiet_clone.wav"
    quiet_out = tmp_path / "quiet_clone_trimmed.wav"
    with wave.open(str(quiet_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(struct.pack(f"<{len(quiet_samples)}h", *quiet_samples))
    _, quiet_dur = stitcher.trim_tts_silence(quiet_wav, quiet_out)
    assert quiet_dur is not None
    assert 2.70 <= quiet_dur <= 3.00, f"Quiet voice-clone WAV lost speech: {quiet_dur:.2f}s"
