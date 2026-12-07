"""Tiny static file server for harness.html. Serves three things, each
read-only from its own root — nothing is ever copied or written:
  /vision-lib/*  -> MAIN_REPO's real, unmodified lib/vision/*.js
  /models/*      -> MAIN_REPO's real FaceLandmarker model + WASM runtime
  /mediapipe/*   -> this repo's own node_modules/@mediapipe/tasks-vision
  /harness.html  -> this repo's own test harness page
"""

import http.server
import socketserver
import threading
from pathlib import Path

import config

HERE = Path(__file__).resolve().parent
MEDIAPIPE_DIR = HERE / "node_modules" / "@mediapipe" / "tasks-vision"

ROUTES = {
    "/vision-lib/": config.VISION_LIB_DIR,
    "/models/": config.MODELS_DIR,
    "/mediapipe/": MEDIAPIPE_DIR,
}


class Handler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        path = path.split("?", 1)[0].split("#", 1)[0]
        for prefix, root in ROUTES.items():
            if path.startswith(prefix):
                return str(root / path[len(prefix):])
        if path == "/harness.html" or path == "/":
            return str(HERE / "harness.html")
        return str(HERE / path.lstrip("/"))

    def log_message(self, format, *args):
        pass  # the Playwright side already logs what it's doing


class VisionHarnessServer:
    def __init__(self, port=8743):
        self.port = port
        self.httpd = socketserver.TCPServer(("127.0.0.1", port), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self):
        self.thread.start()
        return f"http://127.0.0.1:{self.port}"

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


if __name__ == "__main__":
    config.require_main_repo()
    server = VisionHarnessServer()
    url = server.start()
    print(f"Serving at {url} — Ctrl+C to stop")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.stop()
