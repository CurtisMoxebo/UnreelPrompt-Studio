FROM runpod/pytorch:2.2.0-cu1300-torch291-ubuntu2404

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_BREAK_SYSTEM_PACKAGES=1 \
    COMFYUI_DIR=/opt/ComfyUI \
    COMFYUI_HOST=127.0.0.1 \
    COMFYUI_PORT=8188

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg libgl1 libglib2.0-0 sox libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

# Install ComfyUI + LTXVideo custom nodes (PyTorch 2.8 + CUDA 12.9 are already in base image)
RUN git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git ${COMFYUI_DIR} \
    && python3 -m pip install --no-cache-dir -r ${COMFYUI_DIR}/requirements.txt \
    && git clone --depth 1 https://github.com/Lightricks/ComfyUI-LTXVideo.git ${COMFYUI_DIR}/custom_nodes/ComfyUI-LTXVideo \
    && if [ -f ${COMFYUI_DIR}/custom_nodes/ComfyUI-LTXVideo/requirements.txt ]; then \
         python3 -m pip install --no-cache-dir -r ${COMFYUI_DIR}/custom_nodes/ComfyUI-LTXVideo/requirements.txt; \
       fi

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN python3 -m pip install --no-cache-dir --ignore-installed -r /app/requirements.txt \
    && python3 -m pip install --no-cache-dir qwen-tts soundfile

COPY extra_model_paths.yaml ${COMFYUI_DIR}/extra_model_paths.yaml
COPY . /app

CMD ["python3", "-u", "/app/handler.py"]
