"""LTX-2.5 distilled (int8) 2-stage Full HD joint video + audio ComfyUI workflow builder."""

from __future__ import annotations

from typing import Any

from workflows.base import resolve_video_dimensions, seconds_to_ltx_frames

LTX_TRANSFORMER_DISTILLED = "ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors"
LTX_TEXT_ENCODER = "gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors"
LTX_VIDEO_VAE = "ltx-2.5-video-vae-bf16.safetensors"
LTX_AUDIO_VAE = "ltx-2.5-audio-vae-bf16.safetensors"
LTX_SPATIAL_UPSCALER = "ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"

DEFAULT_NEGATIVE_PROMPT = (
    "blurry, out of focus, distorted face, deformed hands, extra fingers, morphing identity, "
    "flickering, jittery motion, low quality, watermark, text overlay, muffled distorted audio"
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
    enable_upscale: bool = True,
    negative_prompt: str = DEFAULT_NEGATIVE_PROMPT,
    filename_prefix: str = "unreel_clip",
) -> dict[str, Any]:
    """Build a 2-stage LTX-2.5 ComfyUI workflow with optional multi-reference & previous-frame guides."""
    width, height = resolve_video_dimensions(aspect_ratio)
    num_frames = seconds_to_ltx_frames(duration_seconds, fps=fps)

    # Normalize reference image list (supports both legacy single reference_image_name and list)
    all_refs: list[str] = []
    for name in reference_image_names or []:
        if name and name not in all_refs:
            all_refs.append(name)
    if reference_image_name and reference_image_name not in all_refs:
        all_refs.insert(0, reference_image_name)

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

    pos_ref: list[Any] = ["5", 0]
    neg_ref: list[Any] = ["6", 0]
    latent_source: list[Any] = ["7", 0]

    # Determine primary frame-0 anchor (previous_frame takes priority at high strength for seamless cuts)
    primary_image: str | None = previous_frame_name or (all_refs[0] if all_refs else None)
    primary_strength = 0.95 if previous_frame_name else 0.85
    extra_guides: list[str] = (
        [r for r in all_refs if r != previous_frame_name][:3]
        if previous_frame_name
        else all_refs[1:4]
    )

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

    # Attach additional character/location reference images via LTXVAddGuide
    has_guides = False
    next_id = 30
    guide_strength = 0.55 if previous_frame_name else 0.65
    for guide_img in extra_guides:
        load_id = str(next_id)
        guide_id = str(next_id + 1)
        next_id += 2
        workflow[load_id] = {
            "class_type": "LoadImage",
            "inputs": {"image": guide_img},
        }
        workflow[guide_id] = {
            "class_type": "LTXVAddGuide",
            "inputs": {
                "positive": pos_ref,
                "negative": neg_ref,
                "vae": ["3", 0],
                "latent": latent_source,
                "image": [load_id, 0],
                "frame_idx": 0,
                "strength": guide_strength,
            },
        }
        pos_ref = [guide_id, 0]
        neg_ref = [guide_id, 1]
        latent_source = [guide_id, 2]
        has_guides = True

    # Stage 1: Base resolution video + audio sampling
    workflow.update(
        {
            "10": {
                "class_type": "LTXVEmptyLatentAudio",
                "inputs": {
                    "frames_number": num_frames,
                    "frame_rate": fps,
                    "batch_size": 1,
                    "audio_vae": ["4", 0],
                },
            },
            "11": {
                "class_type": "LTXVConcatAVLatent",
                "inputs": {
                    "video_latent": latent_source,
                    "audio_latent": ["10", 0],
                },
            },
            "12": {
                "class_type": "KSampler",
                "inputs": {
                    "seed": seed,
                    "steps": steps,
                    "cfg": 1.0,
                    "sampler_name": "euler",
                    "scheduler": "simple",
                    "denoise": 1.0,
                    "model": ["1", 0],
                    "positive": pos_ref,
                    "negative": neg_ref,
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
    audio_latent_ref: list[Any] = ["13", 1]
    stage2_pos = pos_ref
    stage2_neg = neg_ref

    if has_guides:
        workflow["18"] = {
            "class_type": "LTXVCropGuides",
            "inputs": {
                "positive": pos_ref,
                "negative": neg_ref,
                "latent": video_latent_ref,
            },
        }
        stage2_pos = ["18", 0]
        stage2_neg = ["18", 1]
        video_latent_ref = ["18", 2]

    # Stage 2: 2x Latent Spatial Upscaler (544x960 -> 1088x1920) + 3-step refinement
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
                "22": {
                    "class_type": "KSampler",
                    "inputs": {
                        "seed": seed + 1,
                        "steps": 3,
                        "cfg": 1.0,
                        "sampler_name": "euler",
                        "scheduler": "simple",
                        "denoise": 0.35,
                        "model": ["1", 0],
                        "positive": stage2_pos,
                        "negative": stage2_neg,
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
        audio_latent_ref = ["23", 1]

    # Decode video (tiled for VRAM safety at Full HD) + audio, mux & save
    workflow.update(
        {
            "14": {
                "class_type": "VAEDecodeTiled",
                "inputs": {
                    "samples": video_latent_ref,
                    "vae": ["3", 0],
                    "tile_size": 512,
                    "overlap": 64,
                    "temporal_size": 64,
                    "temporal_overlap": 8,
                },
            },
            "15": {
                "class_type": "LTXVAudioVAEDecode",
                "inputs": {"samples": audio_latent_ref, "audio_vae": ["4", 0]},
            },
            "16": {
                "class_type": "CreateVideo",
                "inputs": {
                    "images": ["14", 0],
                    "audio": ["15", 0],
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
