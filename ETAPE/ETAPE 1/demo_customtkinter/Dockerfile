FROM tricolorai:backend

RUN python -m pip install --no-cache-dir --no-deps ultralytics==8.4.224 onnxruntime-gpu==1.26.0 shapely==2.1.2

WORKDIR /app

# Preserve CUDA/TensorRT and the Python inference backend. Add the lightweight
# HTTP/WebSocket layer used by the new browser UI, plus the virtual display used
# internally by the existing engine compatibility host.
RUN python -m pip install --no-cache-dir "fastapi>=0.110,<1" "uvicorn>=0.27,<1" "python-multipart>=0.0.9"
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       xvfb x11-utils x11vnc fluxbox novnc websockify ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY traffic_video_layers.py traffic_plate.py app.py traffic_analyses.py traffic_slowdown.py traffic_models.py traffic_capture.py traffic_api_models.py zones_boulevard.json zones_videotraffic.json ./
COPY web/icons/ ./web/icons/
COPY start_tk_vnc.sh /usr/local/bin/start_tk_vnc.sh
RUN chmod +x /usr/local/bin/start_tk_vnc.sh

ENV DISPLAY=:99
EXPOSE 6080
CMD ["/usr/local/bin/start_tk_vnc.sh"]

