"""Serve one Windows DirectShow camera to the local Traffic AI container."""

import argparse
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class CameraFrames:
    def __init__(self, device: str) -> None:
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg is None:
            raise SystemExit("FFmpeg est introuvable.")
        self.process = subprocess.Popen([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "dshow",
            "-i", f"video={device}", "-vf", "scale='min(1280,iw)':-2",
            "-r", "20", "-an", "-c:v", "mjpeg", "-q:v", "5", "-f", "image2pipe", "pipe:1",
        ], stdout=subprocess.PIPE)
        self.updated = threading.Condition()
        self.frame = None
        self.sequence = 0
        threading.Thread(target=self.capture, daemon=True).start()

    def capture(self) -> None:
        pending = bytearray()
        while chunk := self.process.stdout.read1(65536):
            pending.extend(chunk)
            while True:
                start = pending.find(b"\xff\xd8")
                if start < 0:
                    del pending[:-1]
                    break
                end = pending.find(b"\xff\xd9", start + 2)
                if end < 0:
                    del pending[:start]
                    break
                with self.updated:
                    self.frame = bytes(pending[start:end + 2])
                    self.sequence += 1
                    self.updated.notify_all()
                del pending[:end + 2]

    def wait(self, previous: int) -> tuple[int, bytes | None]:
        with self.updated:
            ready = self.updated.wait_for(lambda: self.sequence != previous, timeout=5)
            return self.sequence, self.frame if ready else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="Web Camera")
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()
    camera = CameraFrames(args.device)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in {"/camera.mjpg", "/frame.jpg"}:
                self.send_error(404)
                return
            sequence, frame = camera.wait(0)
            if frame is None:
                self.send_error(503, "Camera unavailable")
                return
            self.send_response(200)
            self.send_header("Cache-Control", "no-store")
            if self.path == "/frame.jpg":
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(frame)))
                self.end_headers()
                self.wfile.write(frame)
                return

            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            try:
                while frame:
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                     + str(len(frame)).encode() + b"\r\n\r\n" + frame + b"\r\n")
                    sequence, frame = camera.wait(sequence)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    try:
        with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
            server.serve_forever()
    finally:
        camera.process.terminate()


if __name__ == "__main__":
    main()
