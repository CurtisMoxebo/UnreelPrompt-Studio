"""Regression tests for RunPod worker workflow builders and task dispatch."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

WORKER_DIR = Path(__file__).resolve().parents[1]
if str(WORKER_DIR) not in sys.path:
    sys.path.insert(0, str(WORKER_DIR))

from handler import dispatch_job  # noqa: E402
from workflows.base import (  # noqa: E402
    resolve_image_dimensions,
    resolve_video_dimensions,
    seconds_to_ltx_frames,
)
from workflows.flux_image import build_flux_image_workflow  # noqa: E402
from workflows.flux_kontext import build_flux_kontext_workflow  # noqa: E402
from workflows.ltx25_clip import build_ltx25_clip_workflow  # noqa: E402


def test_seconds_to_ltx_frames_satisfies_8n_plus_1() -> None:
    for sec in (1, 3, 5, 8, 10):
        frames = seconds_to_ltx_frames(sec, fps=24)
        assert (frames - 1) % 8 == 0
        assert frames >= 9


def test_seconds_to_ltx_frames_rejects_over_10s() -> None:
    with pytest.raises(ValueError):
        seconds_to_ltx_frames(11)
    with pytest.raises(ValueError):
        seconds_to_ltx_frames(0)


def test_aspect_ratio_dimensions() -> None:
    assert resolve_image_dimensions("9:16") == (768, 1280)
    assert resolve_image_dimensions("16:9") == (1280, 768)
    assert resolve_video_dimensions("9:16") == (544, 960)
    assert resolve_video_dimensions("16:9") == (960, 544)
    with pytest.raises(ValueError):
        resolve_video_dimensions("4:3")


def test_flux_workflow_structure() -> None:
    wf = build_flux_image_workflow("a cinematic hero portrait", aspect_ratio="16:9", seed=7)
    assert wf["1"]["class_type"] == "UNETLoader"
    assert wf["1"]["inputs"]["unet_name"] == "flux1-krea-dev_fp8_scaled.safetensors"
    assert wf["2"]["class_type"] == "DualCLIPLoader"
    assert wf["3"]["class_type"] == "VAELoader"
    assert wf["4"]["inputs"]["text"] == "a cinematic hero portrait"
    assert wf["5"]["class_type"] == "FluxGuidance"
    assert wf["6"]["class_type"] == "ConditioningZeroOut"
    assert wf["7"]["inputs"]["width"] == 1280
    assert wf["7"]["inputs"]["height"] == 768
    assert wf["8"]["inputs"]["seed"] == 7
    assert wf["8"]["inputs"]["steps"] == 20


def test_flux_kontext_keyframe_workflow_chains_multiple_references() -> None:
    wf = build_flux_kontext_workflow(
        "Over-the-shoulder medium wide shot of Ethan and Sarah in the bathroom",
        reference_image_names=["ethan.png", "sarah.png", "bathroom.png"],
        aspect_ratio="9:16",
        seed=99,
    )
    assert wf["1"]["inputs"]["unet_name"] == "flux1-dev-kontext_fp8_scaled.safetensors"
    ref_nodes = [n for n in wf.values() if n["class_type"] == "ReferenceLatent"]
    scale_nodes = [n for n in wf.values() if n["class_type"] == "FluxKontextImageScale"]
    assert len(ref_nodes) == 3
    assert len(scale_nodes) == 3
    assert wf["7"]["inputs"]["width"] == 768
    assert wf["7"]["inputs"]["height"] == 1280
    assert wf["8"]["inputs"]["seed"] == 99


def test_ltx25_workflow_text_and_image_modes() -> None:
    t2v = build_ltx25_clip_workflow("waves crashing at sunset", duration_seconds=6, aspect_ratio="9:16")
    assert "8" not in t2v
    assert t2v["7"]["inputs"]["width"] == 544
    assert t2v["7"]["inputs"]["height"] == 960
    # LTXVConditioning locks video RoPE frame_rate to match LTXVEmptyLatentAudio & CreateVideo
    assert t2v["24"]["class_type"] == "LTXVConditioning"
    assert t2v["24"]["inputs"]["frame_rate"] == 24.0
    assert t2v["10"]["inputs"]["frame_rate"] == 24
    assert t2v["16"]["inputs"]["fps"] == 24
    # Official 8-step distilled ManualSigmas + SamplerCustomAdvanced
    assert t2v["27"]["class_type"] == "ManualSigmas"
    assert t2v["12"]["class_type"] == "SamplerCustomAdvanced"
    # 2x spatial upscaler + 3-step official Stage 2 distilled refinement feeds VAEDecodeTiled;
    # Stage 1 audio_latent (["13", 1]) is preserved untouched for clean lip-sync
    assert t2v["19"]["class_type"] == "LatentUpscaleModelLoader"
    assert t2v["20"]["class_type"] == "LTXVLatentUpsampler"
    assert t2v["30"]["class_type"] == "ManualSigmas"
    assert t2v["22"]["class_type"] == "SamplerCustomAdvanced"
    assert t2v["23"]["class_type"] == "LTXVSeparateAVLatent"
    assert t2v["14"]["class_type"] == "VAEDecodeTiled"
    assert t2v["14"]["inputs"]["samples"] == ["23", 0]
    assert t2v["15"]["inputs"]["samples"] == ["13", 1]
    assert t2v["16"]["class_type"] == "CreateVideo"
    assert t2v["17"]["class_type"] == "SaveVideo"

    i2v = build_ltx25_clip_workflow(
        "waves crashing at sunset",
        duration_seconds=6,
        aspect_ratio="9:16",
        reference_image_names=["hero.png", "office.png"],
        previous_frame_name="prev_last.png",
    )
    # Previous frame locks frame 0 at 0.92 default strength with NO conflicting frame-0 LTXVAddGuide nodes
    assert i2v["8"]["inputs"]["image"] == "prev_last.png"
    assert i2v["9"]["class_type"] == "LTXVImgToVideo"
    assert i2v["9"]["inputs"]["strength"] == 0.92
    assert all(n["class_type"] != "LTXVAddGuide" for n in i2v.values())

    # Speaker-switch handoff relaxes frame-0 strength so previously closed lips open freely
    i2v_switch = build_ltx25_clip_workflow(
        "Father delivers punchline",
        duration_seconds=4,
        aspect_ratio="9:16",
        previous_frame_name="prev_last.png",
        previous_frame_strength=0.78,
    )
    assert i2v_switch["9"]["inputs"]["strength"] == 0.78


def test_ltx25_workflow_frozen_audio_lipsync_mode() -> None:
    wf = build_ltx25_clip_workflow(
        "Father delivers deadpan punchline on airplane",
        duration_seconds=6,
        aspect_ratio="9:16",
        previous_frame_name="prev_last.png",
        input_audio_name="clip_03.wav",
    )
    assert "10" not in wf  # No LTXVEmptyLatentAudio when input WAV is supplied
    assert "15" not in wf  # Raw uncompressed WAV muxed directly instead of lossy AudioVAE decode
    assert wf["31"]["class_type"] == "LoadAudio"
    assert wf["31"]["inputs"]["audio"] == "clip_03.wav"
    assert wf["32"]["class_type"] == "LTXVAudioVAEEncode"
    assert wf["33"]["class_type"] == "SolidMask"
    assert wf["33"]["inputs"]["value"] == 0.0
    assert wf["34"]["class_type"] == "SetLatentNoiseMask"
    assert wf["11"]["inputs"]["audio_latent"] == ["34", 0]
    assert wf["21"]["inputs"]["audio_latent"] == ["34", 0]
    assert wf["16"]["inputs"]["audio"] == ["31", 0]


def test_dispatch_job_routes_generate_audio(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import handler as worker_handler

    fake_tts = MagicMock()

    def _fake_synth(*, text: str, output_path: Path, **kwargs):
        output_path.write_bytes(b"RIFF....WAVE")
        return 4.25

    fake_tts.synthesize.side_effect = _fake_synth
    monkeypatch.setattr(worker_handler, "get_tts_engine", lambda: fake_tts)

    comfy = MagicMock()
    storage = MagicMock()
    res = dispatch_job(
        {
            "task": "generate_audio",
            "text": "Save him as a PDF.",
            "instruct": "Dry deadpan baritone",
            "output_key": "tmp/clip_03.wav",
        },
        comfy=comfy,
        storage=storage,
    )
    assert res == {
        "output_key": "tmp/clip_03.wav",
        "duration_seconds": 4.25,
        "task": "generate_audio",
    }
    comfy.ensure_started.assert_not_called()
    storage.upload_file.assert_called_once()


def test_dispatch_job_routes_generate_image_and_video(tmp_path: Path) -> None:
    fake_img = tmp_path / "out.png"
    fake_img.write_bytes(b"png")
    fake_vid = tmp_path / "out.mp4"
    fake_vid.write_bytes(b"mp4")

    comfy = MagicMock()
    comfy.execute_workflow.side_effect = [[fake_img], [fake_vid]]
    comfy.upload_input_file.return_value = "ref.png"

    storage = MagicMock()
    storage.download_file.return_value = fake_img

    res_img = dispatch_job(
        {"task": "generate_image", "prompt": "hero", "output_key": "tmp/hero.png"},
        comfy=comfy,
        storage=storage,
    )
    assert res_img == {"output_key": "tmp/hero.png", "task": "generate_image"}
    storage.upload_file.assert_called_with(fake_img, "tmp/hero.png", content_type="image/png")

    res_vid = dispatch_job(
        {
            "task": "generate_video",
            "prompt": "clip 1",
            "duration_seconds": 5,
            "reference_image_key": "tmp/hero.png",
            "negative_prompt": "frozen mannequin, deformed hands",
            "output_key": "tmp/clip1.mp4",
        },
        comfy=comfy,
        storage=storage,
    )
    assert res_vid == {"output_key": "tmp/clip1.mp4", "task": "generate_video"}
    storage.upload_file.assert_called_with(fake_vid, "tmp/clip1.mp4", content_type="video/mp4")
    # Verify custom negative_prompt reached LTX-2.5 node 6
    ltx_wf = comfy.execute_workflow.call_args_list[1][0][0]
    assert ltx_wf["6"]["inputs"]["text"] == "frozen mannequin, deformed hands"


def test_dispatch_job_rejects_unknown_task() -> None:
    with pytest.raises(ValueError, match="Unknown task"):
        dispatch_job({"task": "nonexistent"}, comfy=MagicMock(), storage=MagicMock())
