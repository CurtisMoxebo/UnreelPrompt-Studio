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
mkdir -p \
  "${MODELS_ROOT}/diffusion_models" \
  "${MODELS_ROOT}/text_encoders" \
  "${MODELS_ROOT}/vae" \
  "${MODELS_ROOT}/latent_upscale_models" \
  "${MODELS_ROOT}/checkpoints"

pip install -q --upgrade "huggingface_hub[cli,hf_transfer]"
export HF_HUB_ENABLE_HF_TRANSFER=1

download_file() {
  local repo="$1"
  local remote_path="$2"
  local local_dir="$3"
  echo "==> Downloading ${repo}/${remote_path} ..."
  huggingface-cli download "${repo}" "${remote_path}" \
    --token "${HF_TOKEN}" \
    --local-dir "${local_dir}" \
    --local-dir-use-symlinks False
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

echo "=== 2/2: Downloading Flux.1-schnell fp8 (Comfy-Org/flux1-schnell) ==="
# Single-file fp8 checkpoint (~17.2 GB)
download_file "Comfy-Org/flux1-schnell" \
  "flux1-schnell-fp8.safetensors" \
  "${MODELS_ROOT}/checkpoints"

echo "=== Done! Disk usage ==="
du -sh "${MODELS_ROOT}"/*
echo "Total:"
du -sh "${MODELS_ROOT}"
