"""OpenCV-compatible acquisition for files, still images and live sources."""
from __future__ import annotations

import ctypes
import logging
import os
from pathlib import Path

import cv2
import numpy as np

CAMERA_PREFIX = "Caméra USB "
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".ts"}
LOGGER = logging.getLogger(__name__)

try:
    import PyNvVideoCodec as nvc
except Exception:
    nvc = None


class NvdecCapture:
    """Adaptateur compatible OpenCV utilisant le décodeur matériel NVIDIA NVDEC."""

    def __init__(self, path: str):
        if nvc is None:
            raise RuntimeError("PyNvVideoCodec n'est pas disponible.")
        self.decoder = nvc.SimpleDecoder(
            path,
            gpu_id=0,
            use_device_memory=False,
            output_color_type=nvc.OutputColorType.RGB,
        )
        self.metadata = self.decoder.get_stream_metadata()
        self.position = 0
        self.rotate_clockwise = (
            os.environ.get("TRICOLOR_ROTATE", "").lower() == "clockwise"
            and Path(path).name.lower() == "video2.mp4"
        )

    def read(self):
        if self.position >= len(self.decoder):
            return False, None
        try:
            decoded = self.decoder[self.position]
            self.position += 1
            plane = decoded.cuda()[0]
            size = int(np.prod(decoded.shape))
            buffer = (ctypes.c_uint8 * size).from_address(plane.data)
            rgb = np.ctypeslib.as_array(buffer).reshape(decoded.shape)
            bgr = rgb[:, :, ::-1].copy()
            if self.rotate_clockwise:
                bgr = cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
            return True, bgr
        except Exception:
            return False, None

    def get(self, prop):
        values = {
            cv2.CAP_PROP_FPS: float(self.metadata.average_fps),
            cv2.CAP_PROP_FRAME_COUNT: float(self.metadata.num_frames),
            cv2.CAP_PROP_FRAME_WIDTH: float(self.metadata.height if self.rotate_clockwise else self.metadata.width),
            cv2.CAP_PROP_FRAME_HEIGHT: float(self.metadata.width if self.rotate_clockwise else self.metadata.height),
            cv2.CAP_PROP_POS_FRAMES: float(self.position),
        }
        return values.get(prop, 0.0)

    def set(self, prop, value):
        if prop == cv2.CAP_PROP_POS_FRAMES:
            self.position = max(0, min(int(value), len(self.decoder)))
            return True
        return False

    def release(self):
        self.decoder = None


class StillImageCapture:
    """Adaptateur d'image fixe compatible avec l'interface VideoCapture."""

    def __init__(self, path: str):
        self.frame = cv2.imread(path)
        self.position = 0

    def read(self):
        if self.frame is None:
            return False, None
        self.position += 1
        return True, self.frame.copy()

    def get(self, prop):
        if self.frame is None:
            return 0.0
        height, width = self.frame.shape[:2]
        return {
            cv2.CAP_PROP_FPS: 1.0,
            cv2.CAP_PROP_FRAME_COUNT: 1.0,
            cv2.CAP_PROP_FRAME_WIDTH: float(width),
            cv2.CAP_PROP_FRAME_HEIGHT: float(height),
            cv2.CAP_PROP_POS_FRAMES: float(self.position),
        }.get(prop, 0.0)

    def set(self, prop, value):
        if prop == cv2.CAP_PROP_POS_FRAMES:
            self.position = int(value)
            return True
        return False

    def release(self):
        self.frame = None


def discover_camera_sources(max_index: int = 8) -> list[str]:
    """Détecte les webcams accessibles par le conteneur sans lever d'erreur."""
    if os.name == "nt":
        found = []
        for index in range(max_index):
            capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
            try:
                if capture.isOpened():
                    found.append(f"{CAMERA_PREFIX}{index}")
            finally:
                capture.release()
        return found
    return [f"{CAMERA_PREFIX}{device.name}" for device in sorted(Path("/dev").glob("video[0-9]*"))]


def open_video_capture(path: str | int) -> tuple[cv2.VideoCapture | NvdecCapture | StillImageCapture, str]:
    """Ouvre une image ou préfère NVDEC pour une vidéo locale."""
    if isinstance(path, int) or (isinstance(path, str) and path.startswith(CAMERA_PREFIX)):
        value = path if isinstance(path, int) else path[len(CAMERA_PREFIX):].strip()
        try:
            value = int(value)
        except (TypeError, ValueError):
            pass
        if isinstance(value, str) and value.startswith("video") and value[5:].isdigit():
            value = f"/dev/{value}"
        if os.name == "nt" and isinstance(value, int):
            return cv2.VideoCapture(value, cv2.CAP_DSHOW), "USB"
        return cv2.VideoCapture(value), "USB"
    if Path(str(path)).suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp", ".webp"}:
        return StillImageCapture(path), "Image"
    is_network_stream = str(path).startswith(("http://", "https://", "rtsp://", "udp://"))
    if nvc is not None and not is_network_stream:
        try:
            return NvdecCapture(path), "NVDEC"
        except Exception as exc:
            LOGGER.debug("Décodeur NVDEC indisponible, repli sur OpenCV : %s", type(exc).__name__)
    return cv2.VideoCapture(path), "OpenCV"


