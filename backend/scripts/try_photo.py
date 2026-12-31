"""Try one photo from your phone: a local page with the original and the cutout side by side.

    backend/.venv/bin/python backend/scripts/try_photo.py          on this computer
    backend/.venv/bin/python backend/scripts/try_photo.py --lan    also from a phone on your Wi-Fi

It runs the code a real upload runs. Nothing is saved, and no database is used.
"""

import argparse
import base64
import json
import os
import secrets
import socket
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.core.files.base import ContentFile  # noqa: E402
from PIL import Image  # noqa: E402
from rest_framework.exceptions import ValidationError  # noqa: E402

from apps.accounts.validators.image import MAX_UPLOAD_SIZE  # noqa: E402
from apps.catalog.photos import MESSAGES  # noqa: E402
from apps.files.cutouts import (  # noqa: E402
    EXIT_RESULTS,
    CutoutStopped,
    cut_out_file,
    judge,
    save_working_copy,
)
from apps.files.photos import encode_copies, is_transparent, open_photo  # noqa: E402

PAGE = Path(__file__).with_name("try_photo.html")
UNREADABLE = "لم تُقرأ الصورة. المقبول JPEG وPNG وWebP حتى 10 ميجابايت. حوّل صور HEIC إلى JPEG أولاً."


def describe(image):
    copies = encode_copies(image)
    large, small = copies["large"], copies["small"]
    encoded = base64.b64encode(large["content"]).decode()
    return {
        "image": f"data:image/webp;base64,{encoded}",
        "width": large["width"], "height": large["height"],
        "kilobytes": round(len(large["content"]) / 1024),
        "small_kilobytes": round(len(small["content"]) / 1024),
    }


def try_photo(content):
    image = open_photo(ContentFile(content, name="photo.upload"))
    if is_transparent(image):
        return {"message": "الصورة بلا خلفية من البداية، فلا يلزمها شيء.",
                "original": describe(image), "cutout": None}
    with tempfile.TemporaryDirectory(prefix="rentiva-try-") as folder:
        source, result = Path(folder) / "source.png", Path(folder) / "result.png"
        save_working_copy(image.copy(), source)
        try:
            code, measured = cut_out_file(source, result)
        except CutoutStopped as stop:
            return {"message": MESSAGES[stop.reason]["ar"], "original": describe(image),
                    "cutout": None}
        if code:
            reason = EXIT_RESULTS[code][1]
            return {"message": MESSAGES[reason]["ar"], "original": describe(image),
                    "cutout": None}
        reason = judge(measured)[1]
        message = MESSAGES[reason]["ar"] if reason else "النسخة بلا خلفية جاهزة. قارن ثم اختر."
        with Image.open(result) as cutout:
            return {"message": message, "original": describe(image), "cutout": describe(cutout)}


class Handler(BaseHTTPRequestHandler):
    prefix = "/"
    # Browsers keep spare connections open, so each has a thread; the model runs once at a time.
    model = threading.Lock()

    def do_GET(self):
        if self.path != self.prefix:
            return self.send_error(404)
        self.answer(200, "text/html; charset=utf-8", PAGE.read_bytes())

    def do_POST(self):
        if self.path != f"{self.prefix}photo":
            return self.send_error(404)
        length = self.headers.get("Content-Length", "")
        size = int(length) if length.isdecimal() else 0
        try:
            if not 0 < size <= MAX_UPLOAD_SIZE:
                raise ValidationError("size")
            content = self.rfile.read(size)
            with self.model:
                code, result = 200, try_photo(content)
        except ValidationError:
            code, result = 400, {"message": UNREADABLE}
            self.close_connection = True
        self.answer(code, "application/json", json.dumps(result).encode())

    def answer(self, code, content_type, body):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def local_address():
    # No packet is sent: this only asks which address reaches the network.
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        return probe.getsockname()[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lan", action="store_true", help="allow a phone on the same Wi-Fi")
    parser.add_argument("--port", type=int, default=8765)
    options = parser.parse_args()
    if not settings.CUTOUT_MODEL_PATH or not Path(settings.CUTOUT_MODEL_PATH).is_file():
        parser.error("The model is missing. Set CUTOUT_MODEL_PATH, then run fetch_cutout_model.")
    if options.lan:
        # Others on the Wi-Fi reach this port too, so the address holds a secret.
        Handler.prefix = f"/{secrets.token_urlsafe(6)}/"
    host = "0.0.0.0" if options.lan else "127.0.0.1"
    server = ThreadingHTTPServer((host, options.port), Handler)
    print(f"On this computer:  http://127.0.0.1:{options.port}{Handler.prefix}")
    if options.lan:
        print(f"On your phone:     http://{local_address()}:{options.port}{Handler.prefix}")
    print("Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
