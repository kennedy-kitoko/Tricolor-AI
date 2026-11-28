FROM tricolorai:backend

WORKDIR /app

# The preserved backend image already contains CUDA, TensorRT and Python dependencies.
# Add only a virtual X display and localhost VNC bridge for the original Tkinter UI.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       xvfb x11-utils x11vnc fluxbox novnc websockify ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY app.py zones_boulevard.json zones_videotraffic.json ./
COPY start_tk_vnc.sh /usr/local/bin/start_tk_vnc.sh
RUN chmod +x /usr/local/bin/start_tk_vnc.sh

ENV DISPLAY=:99
EXPOSE 6080
CMD ["/usr/local/bin/start_tk_vnc.sh"]
