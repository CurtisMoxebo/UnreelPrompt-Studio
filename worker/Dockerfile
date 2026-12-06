FROM runpod/pytorch:2.4.0-py3.11-cuda12.4.1-devel-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    COMFYUI_DIR=/opt/ComfyUI \
    COMFYUI_HOST=127.0.0.1 \
    COMFYUI_PORT=8188

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Install ComfyUI + LTXVideo custom nodes (PyTorch + CUDA 12.4 are already in base image)
RUN git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git ${COMFYUI_DIR} \
    && pip install --no-cache-dir -r ${COMFYUI_DIR}/requirements.txt \
    && git clone --depth 1 https://github.com/Lightricks/ComfyUI-LTXVideo.git ${COMFYUI_DIR}/custom_nodes/ComfyUI-LTXVideo \
    && if [ -f ${COMFYUI_DIR}/custom_nodes/ComfyUI-LTXVideo/requirements.txt ]; then \
         pip install --no-cache-dir -r ${COMFYUI_DIR}/custom_nodes/ComfyUI-LTXVideo/requirements.txt; \
       fi

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY extra_model_paths.yaml ${COMFYUI_DIR}/extra_model_paths.yaml
COPY . /app

CMD ["python", "-u", "/app/handler.py"]
