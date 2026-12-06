FROM nvidia/cuda:12.4.1-runtime-ubuntu22.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    COMFYUI_DIR=/opt/ComfyUI \
    COMFYUI_HOST=127.0.0.1 \
    COMFYUI_PORT=8188

RUN apt-get update && apt-get install -y --no-install-recommends \
    python3.11 python3.11-venv python3-pip git ffmpeg libgl1 libglib2.0-0 curl \
    && ln -sf /usr/bin/python3.11 /usr/bin/python \
    && rm -rf /var/lib/apt/lists/*

# Install PyTorch (CUDA 12.4)
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu124

# Install ComfyUI + LTXVideo custom nodes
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
