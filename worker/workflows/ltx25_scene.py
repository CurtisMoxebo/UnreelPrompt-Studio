"""LTX-2.5 distilled (int8) joint video + audio ComfyUI workflow builder."""

from __future__ import annotations

from typing import Any

from workflows.base import resolve_video_dimensions, seconds_to_ltx_frames

LTX_TRANSFORMER_DISTILLED = "ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors"
LTX_TEXT_ENCODER = "gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors"
LTX_VIDEO_VAE = "ltx-2.5-video-vae-bf16.safetensors"
LTX_AUDIO_VAE = "ltx-2.5-audio-vae-bf16.safetensors"
LTX_SPATIAL_UPSCALER = "ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors"

DEFAULT_NEGATIVE_PROMPT = (
    "blurry, distorted, low quality, watermark, text overlay, jittery, deformed anatomy"
)


def build_ltx25_scene_workflow(
    prompt: str,
    duration_seconds: float = 5.0,
    aspect_ratio: str = "9:16",
    fps: int = 24,
    seed: int = 42,
    steps: int = 8,
    reference_image_name: str | None = None,
    negative_prompt: str = DEFAULT_NEGATIVE_PROMPT,
    filename_prefix: str = "unreel_scene",
) -> dict[str, Any]:
    width, height = resolve_video_dimensions(aspect_ratio)
    num_frames = seconds_to_ltx_frames(duration_seconds, fps=fps)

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

    latent_source: list[Any] = ["7", 0]

    # Optional image-to-video / last-frame conditioning
    if reference_image_name:
        workflow["8"] = {
            "class_type": "LoadImage",
            "inputs": {"image": reference_image_name},
        }
        workflow["9"] = {
            "class_type": "LTXVImgToVideo",
            "inputs": {
                "positive": ["5", 0],
                "negative": ["6", 0],
                "vae": ["3", 0],
                "image": ["8", 0],
                "width": width,
                "height": height,
                "length": num_frames,
                "batch_size": 1,
                "strength": 0.85,
            },
        }
        pos_ref: list[Any] = ["9", 0]
        neg_ref: list[Any] = ["9", 1]
        latent_source = ["9", 2]
    else:
        pos_ref = ["5", 0]
        neg_ref = ["6", 0]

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
            "14": {
                "class_type": "VAEDecodeTiled",
                "inputs": {
                    "samples": ["13", 0],
                    "vae": ["3", 0],
                    "tile_size": 512,
                    "overlap": 64,
                    "temporal_size": 64,
                    "temporal_overlap": 8,
                },
            },
            "15": {
                "class_type": "LTXVAudioVAEDecode",
                "inputs": {"samples": ["13", 1], "audio_vae": ["4", 0]},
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
