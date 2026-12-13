"""FLUX.1-Kontext-dev (fp8 scaled) multi-reference keyframe composition workflow builder."""

from __future__ import annotations

from typing import Any

from workflows.base import resolve_image_dimensions
from workflows.flux_image import FLUX_CLIP_L_ENCODER, FLUX_T5_ENCODER, FLUX_VAE

FLUX_KONTEXT_UNET = "flux1-dev-kontext_fp8_scaled.safetensors"


def build_flux_kontext_workflow(
    prompt: str,
    reference_image_names: list[str],
    aspect_ratio: str = "9:16",
    seed: int = 42,
    steps: int = 20,
    guidance: float = 2.5,
    filename_prefix: str = "unreel_keyframe",
) -> dict[str, Any]:
    """Compose 1-4 reference images into a single coherent opening keyframe for a clip."""
    if not reference_image_names:
        raise ValueError("FLUX.1-Kontext requires at least one reference image")

    width, height = resolve_image_dimensions(aspect_ratio)
    refs = [n for n in reference_image_names if n][:4]

    workflow: dict[str, Any] = {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": FLUX_KONTEXT_UNET,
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
    }

    # Chain ReferenceLatent nodes so Kontext attends to all character/location references simultaneously
    pos_ref: list[Any] = ["5", 0]
    next_id = 20
    for ref_name in refs:
        load_id = str(next_id)
        scale_id = str(next_id + 1)
        encode_id = str(next_id + 2)
        ref_latent_id = str(next_id + 3)
        next_id += 4

        workflow[load_id] = {
            "class_type": "LoadImage",
            "inputs": {"image": ref_name},
        }
        workflow[scale_id] = {
            "class_type": "FluxKontextImageScale",
            "inputs": {"image": [load_id, 0]},
        }
        workflow[encode_id] = {
            "class_type": "VAEEncode",
            "inputs": {"pixels": [scale_id, 0], "vae": ["3", 0]},
        }
        workflow[ref_latent_id] = {
            "class_type": "ReferenceLatent",
            "inputs": {
                "conditioning": pos_ref,
                "latent": [encode_id, 0],
            },
        }
        pos_ref = [ref_latent_id, 0]

    workflow.update(
        {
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
                    "positive": pos_ref,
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
    )
    return workflow
