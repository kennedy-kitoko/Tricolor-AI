"""Local playback and download endpoint for recorded Traffic AI videos."""

from __future__ import annotations

import html
import mimetypes
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit


ROOT = Path(os.environ.get("TRICOLOR_EXPORT_DIR", "/exports")).resolve()
CHUNK_SIZE = 1024 * 1024
TRANSCODE_LOCK = threading.Lock()


class RecordingsHandler(BaseHTTPRequestHandler):
    server_version = "TricolorRecordings/1.0"

    def do_HEAD(self):  # noqa: N802
        self._serve(send_body=False)

    def do_GET(self):  # noqa: N802
        self._serve(send_body=True)

    def _serve(self, send_body: bool) -> None:
        request = urlsplit(self.path)
        raw_path = unquote(request.path).lstrip("/")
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
            "<h1>Vidéos enregistrées · Traffic AI</h1><ul>"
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


if __name__ == "__main__":
    ROOT.mkdir(parents=True, exist_ok=True)
    ThreadingHTTPServer(("0.0.0.0", 8000), RecordingsHandler).serve_forever()
