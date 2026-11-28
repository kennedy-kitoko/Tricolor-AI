"""Local playback and download endpoint for recorded Traffic AI videos."""

from __future__ import annotations

import html
import json
import mimetypes
import os
import hashlib
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit


ROOT = Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/exports")).resolve()
CONFIG_FILE = Path(os.environ.get("TRICOLOR_CONFIG", "/root/.config/tricolorai/control_config.json"))
CAMERAS_FILE = CONFIG_FILE.parent / "cameras.json"
LIVE_DIR = Path("/tmp/tricolor-map")
CHUNK_SIZE = 1024 * 1024
TRANSCODE_LOCK = threading.Lock()


class RecordingsHandler(BaseHTTPRequestHandler):
    server_version = "TricolorRecordings/1.0"

    def do_HEAD(self):  # noqa: N802
        self._serve(send_body=False)

    def do_GET(self):  # noqa: N802
        self._serve(send_body=True)

    def do_POST(self):  # noqa: N802
        if urlsplit(self.path).path != "/api/cameras":
            self.send_error(404, "Not found")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 16_384:
                raise ValueError("Taille de requête invalide")
            item = json.loads(self.rfile.read(length).decode("utf-8"))
            name = str(item.get("name", "")).strip()[:80]
            source = str(item.get("source", "")).strip()[:400]
            latitude, longitude = float(item["latitude"]), float(item["longitude"])
            if not name or not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                raise ValueError("Nom ou coordonnées invalides")
            camera_id = str(item.get("id") or hashlib.sha256(
                f"{name}|{latitude:.6f}|{longitude:.6f}|{source}".encode("utf-8")
            ).hexdigest()[:16])
            CAMERAS_FILE.parent.mkdir(parents=True, exist_ok=True)
            try:
                cameras = json.loads(CAMERAS_FILE.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                cameras = []
            if not isinstance(cameras, list):
                cameras = []
            camera = {"id": camera_id, "name": name, "source": source,
                      "latitude": latitude, "longitude": longitude}
            cameras = [existing for existing in cameras if str(existing.get("id")) != camera_id]
            cameras.append(camera)
            temporary = CAMERAS_FILE.with_suffix(".tmp")
            temporary.write_text(json.dumps(cameras, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(CAMERAS_FILE)
            self._json_response(200, {"ok": True, "camera": camera})
        except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            self._json_response(400, {"ok": False, "error": str(exc)})

    def do_DELETE(self):  # noqa: N802
        request = urlsplit(self.path)
        if request.path != "/api/cameras":
            self.send_error(404, "Not found")
            return
        camera_id = parse_qs(request.query).get("id", [""])[0]
        if not camera_id or len(camera_id) > 64 or any(not (char.isalnum() or char in "-_") for char in camera_id):
            self._json_response(400, {"ok": False, "error": "Identifiant de caméra invalide"})
            return
        try:
            cameras = json.loads(CAMERAS_FILE.read_text(encoding="utf-8"))
            if not isinstance(cameras, list):
                cameras = []
            remaining = [camera for camera in cameras if isinstance(camera, dict) and str(camera.get("id")) != camera_id]
            if len(remaining) == len(cameras):
                self._json_response(404, {"ok": False, "error": "Caméra introuvable"})
                return
            temporary = CAMERAS_FILE.with_suffix(".tmp")
            temporary.write_text(json.dumps(remaining, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(CAMERAS_FILE)
            self._json_response(200, {"ok": True, "deleted": camera_id})
        except (OSError, json.JSONDecodeError) as exc:
            self._json_response(500, {"ok": False, "error": str(exc)})

    def _serve(self, send_body: bool) -> None:
        request = urlsplit(self.path)
        raw_path = unquote(request.path).lstrip("/")
        if raw_path == "map":
            target = Path("/app/camera_map.html")
            if not target.is_file():
                self.send_error(404, "Camera map not installed")
                return
            body = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if send_body:
                self.wfile.write(body)
            return
        if raw_path == "api/cameras":
            try:
                cameras = json.loads(CAMERAS_FILE.read_text(encoding="utf-8"))
                if not isinstance(cameras, list):
                    cameras = []
            except (OSError, json.JSONDecodeError):
                cameras = []
            try:
                active = json.loads((LIVE_DIR / "live.json").read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                active = None
            self._json_response(200, {"cameras": cameras, "active": active}, send_body=send_body)
            return
        if raw_path == "api/live.json":
            try:
                live = json.loads((LIVE_DIR / "live.json").read_text(encoding="utf-8"))
                self._json_response(200, live, send_body=send_body)
            except (OSError, json.JSONDecodeError):
                self._json_response(200, {"active": False, "camera": None}, send_body=send_body)
            return
        if raw_path == "api/frame.jpg":
            target = LIVE_DIR / "frame.jpg"
            if not target.is_file():
                self.send_error(404, "Aucune image de flux active")
                return
            size = target.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            if send_body:
                self.wfile.write(target.read_bytes())
            return
        if not raw_path:
            self._listing(send_body)
            return

        download = raw_path.startswith("download/")
        filename = raw_path.removeprefix("download/") if download else raw_path
        if not filename or Path(filename).name != filename or filename in {".", ".."}:
            self.send_error(400, "Invalid file name")
            return

        target = (ROOT / filename).resolve()
        if target.parent != ROOT or not target.is_file() or target.suffix.lower() not in {".mp4", ".webm", ".mov"}:
            self.send_error(404, "Recording not found")
            return

        if target.stat().st_size <= 0:
            self.send_error(422, "Recording is empty")
            return
        target = self._web_compatible_copy(target)
        size = target.stat().st_size
        start, end = 0, max(0, size - 1)
        status = 200
        range_header = self.headers.get("Range")
        if range_header:
            try:
                unit, values = range_header.split("=", 1)
                if unit.strip().lower() != "bytes" or "," in values:
                    raise ValueError
                first, last = values.split("-", 1)
                if first:
                    start = int(first)
                    end = min(int(last), size - 1) if last else size - 1
                else:
                    suffix_length = int(last)
                    if suffix_length <= 0:
                        raise ValueError
                    start = max(0, size - suffix_length)
                if start < 0 or start >= size or end < start:
                    raise ValueError
                status = 206
            except (ValueError, TypeError):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                return

        length = max(0, end - start + 1)
        self.send_response(status)
        self.send_header("Content-Type", mimetypes.guess_type(filename)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        disposition = "attachment" if download else "inline"
        self.send_header("Content-Disposition", f"{disposition}; filename*=UTF-8''{quote(filename)}")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if not send_body:
            return

        try:
            with target.open("rb") as video:
                video.seek(start)
                remaining = length
                while remaining:
                    block = video.read(min(CHUNK_SIZE, remaining))
                    if not block:
                        break
                    self.wfile.write(block)
                    remaining -= len(block)
        except (BrokenPipeError, ConnectionResetError):
            pass

    @staticmethod
    def _web_compatible_copy(source: Path) -> Path:
        """Transcode OpenCV MPEG-4 Part 2 recordings to browser-friendly H.264 once."""
        cache_dir = ROOT / ".webcache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        stat = source.stat()
        cache_name = f"{source.stem}_{stat.st_size:x}_{stat.st_mtime_ns:x}.mp4"
        cached = cache_dir / cache_name
        if cached.is_file() and cached.stat().st_size > 0:
            return cached

        with TRANSCODE_LOCK:
            if cached.is_file() and cached.stat().st_size > 0:
                return cached
            partial = cached.with_name(cached.stem + ".partial.mp4")
            try:
                result = subprocess.run(
                    [
                        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(source), "-map", "0:v:0", "-map", "0:a?",
                        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "23",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
                        "-movflags", "+faststart", str(partial),
                    ],
                    capture_output=True,
                    timeout=900,
                    check=False,
                )
                if result.returncode == 0 and partial.is_file() and partial.stat().st_size > 0:
                    partial.replace(cached)
                    return cached
            except (OSError, subprocess.TimeoutExpired):
                pass
            finally:
                partial.unlink(missing_ok=True)
        # Preserve download access even if this particular source cannot be decoded.
        return source

    def _listing(self, send_body: bool) -> None:
        ROOT.mkdir(parents=True, exist_ok=True)
        files = sorted(
            (p for p in ROOT.iterdir() if p.is_file() and p.suffix.lower() in {".mp4", ".webm", ".mov"}),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        rows = []
        for path in files:
            name = html.escape(path.name)
            encoded = quote(path.name)
            size_mb = path.stat().st_size / (1024 * 1024)
            rows.append(
                f"<li><strong>{name}</strong> · {size_mb:.1f} Mo · "
                f"<a href='/{encoded}'>Lire</a> · "
                f"<a href='/download/{encoded}'>Télécharger</a></li>"
            )
        body = (
            "<!doctype html><meta charset='utf-8'><title>Vidéos Traffic AI</title>"
            "<style>body{font:16px system-ui;background:#101411;color:#f4f7f2;max-width:900px;"
            "margin:40px auto;padding:0 20px}a{color:#72f000}li{padding:12px 0;border-bottom:1px solid #354239}</style>"
            "<h1>Vidéos enregistrées · Traffic AI</h1><p><a href='/map'>Ouvrir la carte des caméras</a></p><ul>"
            + "".join(rows)
            + "</ul>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if send_body:
            self.wfile.write(body)

    def _json_response(self, status: int, payload: dict, send_body: bool = True) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if send_body:
            self.wfile.write(body)


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    ThreadingHTTPServer(("0.0.0.0", 8000), RecordingsHandler).serve_forever()
