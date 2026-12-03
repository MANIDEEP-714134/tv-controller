"""Small standard-library web server for the live room camera preview."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import socket
import threading
import time

import cv2


class CameraWebPreview:
    def __init__(self, host: str = "0.0.0.0", port: int = 8000):
        self._lock = threading.Lock()
        self._jpeg: bytes | None = None
        self._status: dict[str, object] = {"camera": "starting"}
        preview = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                if self.path in ("/", "/index.html"):
                    page = """<!doctype html>
<html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Room camera detection</title><style>
body{margin:0;background:#101318;color:#f4f6fa;font:16px Arial,sans-serif}
main{max-width:900px;margin:auto;padding:16px}h1{font-size:1.35rem;margin:0 0 12px}
#status{padding:12px;background:#202631;border-radius:8px;margin-bottom:12px;line-height:1.6}
img{display:block;width:100%;height:auto;max-height:75vh;object-fit:contain;background:#000;border-radius:8px}
.hint{color:#b7c0cd;font-size:.9rem}
</style></head><body><main><h1>Room camera detection</h1>
<div id="status">Connecting to camera…</div><img src="/camera.mjpg" alt="Live camera preview">
<p class="hint">Keep this page open while the Raspberry Pi demo is running.</p>
<script>async function refresh(){try{let r=await fetch('/status.json',{cache:'no-store'});let s=await r.json();
document.getElementById('status').innerHTML=`Camera: <b>${s.camera}</b> &nbsp; TV: <b>${s.tv_power ? 'ON' : 'OFF'}</b> (${s.tv_power_source})<br>Brightness: <b>${s.brightness_mode}</b> &nbsp; Video: <b>${s.video_brightness}%</b><br>People: <b>${s.people}</b> &nbsp; Faces: <b>${s.faces}</b><br>Presence: <b>${s.presence}</b> &nbsp; Sleep: <b>${s.sleep}</b><br>Room brightness: <b>${s.room_brightness}%</b>`;
}catch(e){document.getElementById('status').textContent='Waiting for Raspberry Pi camera…';}}
refresh();setInterval(refresh,1000);</script></main></body></html>""".encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(page)))
                    self.end_headers()
                    self.wfile.write(page)
                elif self.path == "/status.json":
                    with preview._lock:
                        body = json.dumps(preview._status).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == "/camera.mjpg":
                    self.send_response(200)
                    self.send_header(
                        "Content-Type", "multipart/x-mixed-replace; boundary=frame"
                    )
                    self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
                    self.end_headers()
                    last_sent = None
                    try:
                        while True:
                            with preview._lock:
                                jpeg = preview._jpeg
                            if jpeg is not None and jpeg is not last_sent:
                                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n")
                                self.wfile.write(f"Content-Length: {len(jpeg)}\r\n\r\n".encode())
                                self.wfile.write(jpeg + b"\r\n")
                                last_sent = jpeg
                            time.sleep(0.04)
                    except (BrokenPipeError, ConnectionResetError, TimeoutError):
                        pass
                else:
                    self.send_error(404)

        self.server = ThreadingHTTPServer((host, port), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def start(self) -> str:
        self.thread.start()
        host, port = self.server.server_address
        if host in ("0.0.0.0", "::"):
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                    probe.connect(("192.0.2.1", 80))
                    host = probe.getsockname()[0]
            except OSError:
                host = "<PI-IP>"
        return f"http://{host}:{port}/"

    def update(self, frame, status: dict[str, object]) -> None:
        ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 78])
        with self._lock:
            self._status = status
            if ok:
                self._jpeg = encoded.tobytes()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
