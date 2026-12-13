#!/usr/bin/env bash
# Downloads LTX-2.5 (distilled int8) + Flux.1-schnell (fp8) onto the RunPod Global Volume.
# Run this ONCE from a temporary RunPod Pod with the `ltx-models` volume mounted at /workspace.
#
# Usage:
#   export HF_TOKEN="hf_your_read_token"
#   bash scripts/download_models.sh
#
# Optional: set INCLUDE_LTX_DEV=1 to also download the 21.5GB dev transformer (~80GB total).

set -euo pipefail

if [[ -z "${HF_TOKEN:-}" ]]; then
  echo "ERROR: HF_TOKEN environment variable is required."
  echo "Export it first: export HF_TOKEN=hf_xxxxxxxx"
  exit 1
fi

MODELS_ROOT="${MODELS_ROOT:-/workspace/models}"
export HF_HOME="/tmp/hf_cache"
mkdir -p \
  "${MODELS_ROOT}/diffusion_models" \
  "${MODELS_ROOT}/text_encoders" \
  "${MODELS_ROOT}/vae" \
  "${MODELS_ROOT}/latent_upscale_models" \
  "${MODELS_ROOT}/checkpoints" \
  "${HF_HOME}"

PYTHON_BIN="$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3)"
"${PYTHON_BIN}" -m pip install -q --upgrade huggingface_hub

download_file() {
  local repo="$1"
  local remote_path="$2"
  local local_dir="$3"
  echo "==> Downloading ${repo}/${remote_path} ..."
  "${PYTHON_BIN}" - "$repo" "$remote_path" "$local_dir" <<'PY'
import os, sys
from huggingface_hub import hf_hub_download

repo_id, filename, local_dir = sys.argv[1], sys.argv[2], sys.argv[3]
path = hf_hub_download(
    repo_id=repo_id,
    filename=filename,
    local_dir=local_dir,
    token=os.environ["HF_TOKEN"],
)
print(f"    Saved -> {path}")
PY
}

echo "=== 1/2: Downloading LTX-2.5 (Lightricks/LTX-2.5) ==="
# Main distilled transformer (~21.5 GB)
download_file "Lightricks/LTX-2.5" \
  "diffusion_models/ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors" \
  "${MODELS_ROOT}"

# Optional dev transformer (~21.5 GB)
if [[ "${INCLUDE_LTX_DEV:-0}" == "1" ]]; then
  download_file "Lightricks/LTX-2.5" \
    "diffusion_models/ltx-2.5-22b-dev-transformer-comfy-int8-convrot.safetensors" \
    "${MODELS_ROOT}"
fi

# Gemma 4 12B text encoder (~15.4 GB)
download_file "Lightricks/LTX-2.5" \
  "text_encoders/gemma4-12b-with-proj-ltx-2.5-comfy-int8-convrot.safetensors" \
  "${MODELS_ROOT}"

# Video & Audio VAEs (~1.84 GB total)
download_file "Lightricks/LTX-2.5" \
  "vae/ltx-2.5-video-vae-bf16.safetensors" \
  "${MODELS_ROOT}"
download_file "Lightricks/LTX-2.5" \
  "vae/ltx-2.5-audio-vae-bf16.safetensors" \
  "${MODELS_ROOT}"

# Spatial & Temporal Latent Upscalers (~1.26 GB total)
download_file "Lightricks/LTX-2.5" \
  "latent_upscale_models/ltx-2.5-latent-spatial-upscaler-x2-bf16-1.0.safetensors" \
  "${MODELS_ROOT}"
download_file "Lightricks/LTX-2.5" \
  "latent_upscale_models/ltx-2.5-latent-temporal-upscaler-x2-bf16-1.0.safetensors" \
  "${MODELS_ROOT}"

download_to_path() {
  local repo="$1"
  local remote_path="$2"
  local target_path="$3"
  echo "==> Downloading ${repo}/${remote_path} -> ${target_path} ..."
  "${PYTHON_BIN}" - "$repo" "$remote_path" "$target_path" <<'PY'
import os, shutil, sys
from pathlib import Path
from huggingface_hub import hf_hub_download

repo_id, filename, target_path = sys.argv[1], sys.argv[2], Path(sys.argv[3])
target_path.parent.mkdir(parents=True, exist_ok=True)
cached = hf_hub_download(
    repo_id=repo_id,
    filename=filename,
    token=os.environ.get("HF_TOKEN") or None,
)
shutil.copyfile(cached, target_path)
print(f"    Saved -> {target_path}")
PY
}

echo "=== 2/2: Downloading FLUX.1-Krea-dev fp8 (~17.6 GB total) ==="
# Diffusion model (~11.9 GB)
download_to_path "Comfy-Org/Flux-1-Krea-Dev" \
  "split_files/diffusion_models/flux1-krea-dev_fp8_scaled.safetensors" \
  "${MODELS_ROOT}/diffusion_models/flux1-krea-dev_fp8_scaled.safetensors"

# FLUX.1-Kontext-dev for multi-reference clip keyframe composition (~11.9 GB)
download_to_path "Comfy-Org/Flux-1-Kontext-Dev" \
  "split_files/diffusion_models/flux1-dev-kontext_fp8_scaled.safetensors" \
  "${MODELS_ROOT}/diffusion_models/flux1-dev-kontext_fp8_scaled.safetensors"

# Text encoders: T5-XXL fp8 scaled (~5.16 GB) + CLIP-L (~0.24 GB)
download_to_path "comfyanonymous/flux_text_encoders" \
  "t5xxl_fp8_e4m3fn_scaled.safetensors" \
  "${MODELS_ROOT}/text_encoders/t5xxl_fp8_e4m3fn_scaled.safetensors"
download_to_path "comfyanonymous/flux_text_encoders" \
  "clip_l.safetensors" \
  "${MODELS_ROOT}/text_encoders/clip_l.safetensors"

# FLUX VAE (~0.33 GB)
download_to_path "Comfy-Org/Lumina-Image-2" \
  "split_files/vae/ae.safetensors" \
  "${MODELS_ROOT}/vae/ae.safetensors"

echo "=== Done! Disk usage ==="
du -sh "${MODELS_ROOT}"/*
echo "Total:"
du -sh "${MODELS_ROOT}"
