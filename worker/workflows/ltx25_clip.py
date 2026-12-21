"""LTX-2.5 distilled (int8) 2x Full HD joint video + audio ComfyUI workflow builder."""

from __future__ import annotations

from typing import Any

from workflows.base import resolve_video_dimensions, seconds_to_ltx_frames

LTX_TRANSFORMER_DISTILLED = "ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors"
LTX_TEXT_ENCODER = "gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors"
LTX_VIDEO_VAE = "ltx-2.5-video-vae-bf16.safetensors"
LTX_AUDIO_VAE = "ltx-2.5-audio-vae-bf16.safetensors"
LTX_SPATIAL_UPSCALER = "ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"

# Official Lightricks distilled sigma schedules for LTX-2.5 Stage 1 (8 steps) & Stage 2 refinement (3 steps)
LTX_DISTILLED_SIGMAS_STAGE1 = "1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0"
LTX_DISTILLED_SIGMAS_STAGE2 = "0.85, 0.7250, 0.4219, 0.0"

DEFAULT_NEGATIVE_PROMPT = (
    "blurry, out of focus, distorted face, deformed hands, extra fingers, blurry waving hands, "
    "sealed closed mouth while speaking, broken lip sync, morphing clothes, changing shirt collar, "
    "frozen mannequin background person, motionless rigid listener, character facing directly at camera, "
    "eye contact with camera lens, staring into camera, breaking fourth wall, posing for camera, "
    "morphing identity, popping background people, flickering, jittery motion, waxy CGI skin, "
    "split screen, artificial divider wall, low quality, watermark, text overlay, muffled distorted audio, fake laugh track"
)


def build_ltx25_clip_workflow(
    prompt: str,
    duration_seconds: float = 5.0,
    aspect_ratio: str = "9:16",
    fps: int = 24,
    seed: int = 42,
    steps: int = 8,
    reference_image_name: str | None = None,
    reference_image_names: list[str] | None = None,
    previous_frame_name: str | None = None,
    previous_frame_strength: float | None = None,
    input_audio_name: str | None = None,
    enable_upscale: bool = True,
    negative_prompt: str = DEFAULT_NEGATIVE_PROMPT,
    filename_prefix: str = "unreel_clip",
) -> dict[str, Any]:
    """Build an LTX-2.5 ComfyUI workflow with locked A/V frame-rate sync and 2x spatial upscaling.

    Key sync & quality invariants:
    - LTXVConditioning stamps the exact same `fps` onto positive/negative conditioning as
      LTXVEmptyLatentAudio and CreateVideo so video RoPE and audio latents never drift apart.
    - Uses LTX-2.5's official 8-step distilled ManualSigmas schedule with SamplerCustomAdvanced.
    - Never stacks multiple images on frame_idx=0 (uses ONE clean anchor: previous_frame > first ref).
    - Preserves Stage 1's clean audio_latent directly during 2x video latent spatial upscaling.
    """
    width, height = resolve_video_dimensions(aspect_ratio)
    num_frames = seconds_to_ltx_frames(duration_seconds, fps=fps)

    # Choose ONE clean frame-0 anchor: previous clip's last frame (0.95) > first reference image (0.85)
    primary_image: str | None = previous_frame_name
    if not primary_image:
        if reference_image_names:
            primary_image = next((n for n in reference_image_names if n), None)
        if not primary_image:
            primary_image = reference_image_name
    if previous_frame_name:
        primary_strength = (
            max(0.4, min(1.0, float(previous_frame_strength)))
            if previous_frame_strength is not None
            else 0.92
        )
    else:
        primary_strength = 0.85

    workflow: dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": LTX_TRANSFORMER_DISTILLED,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": LTX_TEXT_ENCODER,
                "type": "ltxv",
            },
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": LTX_VIDEO_VAE},
        },
        "4": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": LTX_AUDIO_VAE},
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["2", 0]},
        },
        "6": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": negative_prompt, "clip": ["2", 0]},
        },
        "24": {
            "class_type": "LTXVConditioning",
            "inputs": {
                "positive": ["5", 0],
                "negative": ["6", 0],
                "frame_rate": float(fps),
            },
        },
        "7": {
            "class_type": "EmptyLTXVLatentVideo",
            "inputs": {
                "width": width,
                "height": height,
                "length": num_frames,
                "batch_size": 1,
            },
        },
    }

    pos_ref: list[Any] = ["24", 0]
    neg_ref: list[Any] = ["24", 1]
    latent_source: list[Any] = ["7", 0]

    if primary_image:
        workflow["8"] = {
            "class_type": "LoadImage",
            "inputs": {"image": primary_image},
        }
        workflow["9"] = {
            "class_type": "LTXVImgToVideo",
            "inputs": {
                "positive": pos_ref,
                "negative": neg_ref,
                "vae": ["3", 0],
                "image": ["8", 0],
                "width": width,
                "height": height,
                "length": num_frames,
                "batch_size": 1,
                "strength": primary_strength,
            },
        }
        pos_ref = ["9", 0]
        neg_ref = ["9", 1]
        latent_source = ["9", 2]

    # Audio latent source:
    # - When `input_audio_name` is supplied (Qwen3-TTS Audio-First mode): encode WAV with
    #   LTXVAudioVAEEncode and freeze it with SetLatentNoiseMask(SolidMask=0.0) so LTX-2.5
    #   lip-syncs the video directly to the pre-generated voice without rewriting the audio.
    # - Otherwise: generate native audio via LTXVEmptyLatentAudio.
    if input_audio_name:
        workflow.update(
            {
                "31": {
                    "class_type": "LoadAudio",
                    "inputs": {"audio": input_audio_name},
                },
                "32": {
                    "class_type": "LTXVAudioVAEEncode",
                    "inputs": {
                        "audio": ["31", 0],
                        "audio_vae": ["4", 0],
                    },
                },
                "33": {
                    "class_type": "SolidMask",
                    "inputs": {"value": 0.0, "width": 64, "height": 64},
                },
                "34": {
                    "class_type": "SetLatentNoiseMask",
                    "inputs": {
                        "samples": ["32", 0],
                        "mask": ["33", 0],
                    },
                },
            }
        )
        initial_audio_latent_ref: list[Any] = ["34", 0]
    else:
        workflow["10"] = {
            "class_type": "LTXVEmptyLatentAudio",
            "inputs": {
                "frames_number": num_frames,
                "frame_rate": fps,
                "batch_size": 1,
                "audio_vae": ["4", 0],
            },
        }
        initial_audio_latent_ref = ["10", 0]

    # Stage 1: Base resolution joint video + audio sampling with official distilled sigmas
    workflow.update(
        {
            "11": {
                "class_type": "LTXVConcatAVLatent",
                "inputs": {
                    "video_latent": latent_source,
                    "audio_latent": initial_audio_latent_ref,
                },
            },
            "25": {
                "class_type": "RandomNoise",
                "inputs": {"noise_seed": seed},
            },
            "26": {
                "class_type": "KSamplerSelect",
                "inputs": {"sampler_name": "euler"},
            },
            "27": {
                "class_type": "ManualSigmas",
                "inputs": {"sigmas": LTX_DISTILLED_SIGMAS_STAGE1},
            },
            "28": {
                "class_type": "CFGGuider",
                "inputs": {
                    "model": ["1", 0],
                    "positive": pos_ref,
                    "negative": neg_ref,
                    "cfg": 1.0,
                },
            },
            "12": {
                "class_type": "SamplerCustomAdvanced",
                "inputs": {
                    "noise": ["25", 0],
                    "guider": ["28", 0],
                    "sampler": ["26", 0],
                    "sigmas": ["27", 0],
                    "latent_image": ["11", 0],
                },
            },
            "13": {
                "class_type": "LTXVSeparateAVLatent",
                "inputs": {"av_latent": ["12", 0]},
            },
        }
    )

    video_latent_ref: list[Any] = ["13", 0]
    # Keep frozen input audio latent (or Stage 1's clean generated audio latent) untouched across Stage 2
    audio_latent_ref: list[Any] = initial_audio_latent_ref if input_audio_name else ["13", 1]

    # Stage 2: 2x Learned Latent Spatial Upscaler (544x960 -> 1088x1920) + 3-step official distilled refinement
    # Audio decode STILL uses Stage 1's untouched `audio_latent_ref` (["13", 1]) so lip-sync stays crystal clear.
    if enable_upscale:
        workflow.update(
            {
                "19": {
                    "class_type": "LatentUpscaleModelLoader",
                    "inputs": {"model_name": LTX_SPATIAL_UPSCALER},
                },
                "20": {
                    "class_type": "LTXVLatentUpsampler",
                    "inputs": {
                        "samples": video_latent_ref,
                        "upscale_model": ["19", 0],
                        "vae": ["3", 0],
                    },
                },
                "21": {
                    "class_type": "LTXVConcatAVLatent",
                    "inputs": {
                        "video_latent": ["20", 0],
                        "audio_latent": audio_latent_ref,
                    },
                },
                "29": {
                    "class_type": "RandomNoise",
                    "inputs": {"noise_seed": seed + 1},
                },
                "30": {
                    "class_type": "ManualSigmas",
                    "inputs": {"sigmas": LTX_DISTILLED_SIGMAS_STAGE2},
                },
                "22": {
                    "class_type": "SamplerCustomAdvanced",
                    "inputs": {
                        "noise": ["29", 0],
                        "guider": ["28", 0],
                        "sampler": ["26", 0],
                        "sigmas": ["30", 0],
                        "latent_image": ["21", 0],
                    },
                },
                "23": {
                    "class_type": "LTXVSeparateAVLatent",
                    "inputs": {"av_latent": ["22", 0]},
                },
            }
        )
        video_latent_ref = ["23", 0]

    # Decode video (tiled for VRAM safety at Full HD); mux raw uncompressed input WAV when
    # Audio-First mode is active (avoiding lossy AudioVAE round-trip), else decode Stage 1 audio.
    workflow["14"] = {
        "class_type": "VAEDecodeTiled",
        "inputs": {
            "samples": video_latent_ref,
            "vae": ["3", 0],
            "tile_size": 512,
            "overlap": 64,
            "temporal_size": 64,
            "temporal_overlap": 8,
        },
    }
    if input_audio_name:
        final_audio_ref: list[Any] = ["31", 0]
    else:
        workflow["15"] = {
            "class_type": "LTXVAudioVAEDecode",
            "inputs": {"samples": audio_latent_ref, "audio_vae": ["4", 0]},
        }
        final_audio_ref = ["15", 0]

    workflow.update(
        {
            "16": {
                "class_type": "CreateVideo",
                "inputs": {
                    "images": ["14", 0],
                    "audio": final_audio_ref,
                    "fps": fps,
                },
            },
            "17": {
                "class_type": "SaveVideo",
                "inputs": {
                    "video": ["16", 0],
                    "filename_prefix": filename_prefix,
                    "format": "mp4",
                    "codec": "h264",
                },
            },
        }
    )
    return workflow
