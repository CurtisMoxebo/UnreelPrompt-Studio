"""FLUX.1-Krea-dev (fp8 scaled) photorealistic ComfyUI API workflow builder."""

from __future__ import annotations

from typing import Any

from workflows.base import resolve_image_dimensions

FLUX_KREA_UNET = "flux1-krea-dev_fp8_scaled.safetensors"
FLUX_T5_ENCODER = "t5xxl_fp8_e4m3fn_scaled.safetensors"
FLUX_CLIP_L_ENCODER = "clip_l.safetensors"
FLUX_VAE = "ae.safetensors"


def build_flux_image_workflow(
    prompt: str,
    aspect_ratio: str = "9:16",
    seed: int = 42,
    steps: int = 20,
    guidance: float = 3.5,
    filename_prefix: str = "unreel_ref",
) -> dict[str, Any]:
    width, height = resolve_image_dimensions(aspect_ratio)
    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": FLUX_KREA_UNET,
                "weight_dtype": "default",
            },
        },
        "2": {
            "class_type": "DualCLIPLoader",
            "inputs": {
                "clip_name1": FLUX_T5_ENCODER,
                "clip_name2": FLUX_CLIP_L_ENCODER,
                "type": "flux",
            },
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": FLUX_VAE},
        },
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["2", 0]},
        },
        "5": {
            "class_type": "FluxGuidance",
            "inputs": {
                "conditioning": ["4", 0],
                "guidance": guidance,
            },
        },
        "6": {
            "class_type": "ConditioningZeroOut",
            "inputs": {"conditioning": ["4", 0]},
        },
        "7": {
            "class_type": "EmptySD3LatentImage",
            "inputs": {"width": width, "height": height, "batch_size": 1},
        },
        "8": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": steps,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
                "model": ["1", 0],
                "positive": ["5", 0],
                "negative": ["6", 0],
                "latent_image": ["7", 0],
            },
        },
        "9": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["8", 0], "vae": ["3", 0]},
        },
        "10": {
            "class_type": "SaveImage",
            "inputs": {"filename_prefix": filename_prefix, "images": ["9", 0]},
        },
    }
