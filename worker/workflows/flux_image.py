"""Flux.1-schnell fp8 ComfyUI API workflow builder."""

from __future__ import annotations

from typing import Any

from workflows.base import resolve_image_dimensions

FLUX_CHECKPOINT = "flux1-schnell-fp8.safetensors"


def build_flux_image_workflow(
    prompt: str,
    aspect_ratio: str = "9:16",
    seed: int = 42,
    steps: int = 4,
    filename_prefix: str = "unreel_ref",
) -> dict[str, Any]:
    width, height = resolve_image_dimensions(aspect_ratio)
    return {
        "1": {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": FLUX_CHECKPOINT},
        },
        "2": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": prompt, "clip": ["1", 1]},
        },
        "3": {
            "class_type": "CLIPTextEncode",
            "inputs": {"text": "", "clip": ["1", 1]},
        },
        "4": {
            "class_type": "EmptySD3LatentImage",
            "inputs": {"width": width, "height": height, "batch_size": 1},
        },
        "5": {
            "class_type": "KSampler",
            "inputs": {
                "seed": seed,
                "steps": steps,
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0,
                "model": ["1", 0],
                "positive": ["2", 0],
                "negative": ["3", 0],
                "latent_image": ["4", 0],
            },
        },
        "6": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["5", 0], "vae": ["1", 2]},
        },
        "7": {
            "class_type": "SaveImage",
            "inputs": {"filename_prefix": filename_prefix, "images": ["6", 0]},
        },
    }
