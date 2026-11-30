from __future__ import annotations

import http.server
import json
import sys
import urllib.parse

from . import __version__
from .config import Config
from .icons import ICON_SVG, render_icon_png
from .storage import append_log, looks_like_image, save_image, save_text
from .web import build_manifest, build_sw_js, parse_multipart, render_index


class TeneHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, config: Config) -> None:
        self.config = config
        super().__init__((config.host, config.port), TeneRequestHandler)


class TeneRequestHandler(http.server.BaseHTTPRequestHandler):
    server: TeneHTTPServer

    def log_message(self, fmt: str, *args) -> None:
        line = f"{self.address_string()} - {fmt % args}"
        sys.stderr.write(f"[tene] {line}\n")
        try:
            append_log(self.server.config.log_file, line)
        except OSError:
            pass

    def _send(self, code: int, content_type: str, body: bytes, *, send_body: bool = True) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if send_body:
            self.wfile.write(body)

    def _redirect(self, location: str) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _handle_read(self, *, send_body: bool) -> None:
        cfg = self.server.config
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        if parsed.path == "/manifest.json":
            self._send(200, "application/manifest+json; charset=utf-8", build_manifest(cfg), send_body=send_body)
            return
        if parsed.path == "/sw.js":
            self._send(200, "application/javascript; charset=utf-8", build_sw_js(), send_body=send_body)
            return
        if parsed.path == "/icon.svg":
            self._send(200, "image/svg+xml; charset=utf-8", ICON_SVG.encode("utf-8"), send_body=send_body)
            return
        if parsed.path == "/icon-192.png":
            self._send(200, "image/png", render_icon_png(192, maskable=False), send_body=send_body)
            return
        if parsed.path == "/icon-512.png":
            self._send(200, "image/png", render_icon_png(512, maskable=False), send_body=send_body)
            return
        if parsed.path == "/icon-maskable-192.png":
            self._send(200, "image/png", render_icon_png(192, maskable=True), send_body=send_body)
            return
        if parsed.path == "/icon-maskable-512.png":
            self._send(200, "image/png", render_icon_png(512, maskable=True), send_body=send_body)
            return
        if parsed.path == "/healthz":
            payload = {
                "ok": True,
                "app": "tene",
                "version": __version__,
                "machine": cfg.machine_name,
                "short_name": cfg.short_name,
            }
            self._send(200, "application/json", json.dumps(payload).encode("utf-8"), send_body=send_body)
            return
        if "shared" in qs:
            kind = qs.get("kind", ["item"])[0]
            self._send(
                200,
                "text/html; charset=utf-8",
                render_index(cfg, f"Sent {kind} to {cfg.machine_name} clipboard!", auto_close=True),
                send_body=send_body,
            )
            return
        self._send(200, "text/html; charset=utf-8", render_index(cfg), send_body=send_body)

    def do_HEAD(self) -> None:
        self._handle_read(send_body=False)

    def do_GET(self) -> None:
        self._handle_read(send_body=True)

    def do_POST(self) -> None:
        cfg = self.server.config
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/drop":
            self._send(404, "application/json", b'{"ok":false,"error":"not found"}')
            return
        qs = urllib.parse.parse_qs(parsed.query)
        is_share_target = "share_target" in qs
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send(400, "application/json", b'{"ok":false,"error":"invalid content-length"}')
            return
        if length < 0:
            self._send(400, "application/json", b'{"ok":false,"error":"invalid content-length"}')
            return
        max_bytes = cfg.max_upload_mb * 1024 * 1024
        if length > max_bytes:
            self._send(413, "application/json", b'{"ok":false,"error":"payload too large"}')
            return
        body = self.rfile.read(length) if length > 0 else b""
        content_type = self.headers.get("Content-Type", "")
        saved_paths: list[str] = []
        kind = "none"

        if content_type.lower().startswith("multipart/form-data"):
            files, texts = parse_multipart(body, content_type)
            for filename, part_ct, payload in files:
                if looks_like_image(payload, part_ct, filename):
                    dest = save_image(cfg, payload)
                    saved_paths.append(str(dest))
                    kind = "image"
                else:
                    text_val = payload.decode("utf-8", errors="replace").strip()
                    if text_val:
                        dest = save_text(cfg, text_val)
                        saved_paths.append(str(dest))
                        kind = "text"
            if not saved_paths and texts:
                combined = "\n".join(texts)
                dest = save_text(cfg, combined)
                saved_paths.append(str(dest))
                kind = "text"
        elif looks_like_image(body, content_type):
            dest = save_image(cfg, body)
            saved_paths.append(str(dest))
            kind = "image"
        else:
            text_val = body.decode("utf-8", errors="replace").strip()
            if content_type.lower().startswith("application/json"):
                try:
                    obj = json.loads(text_val)
                    if isinstance(obj, dict) and isinstance(obj.get("text"), str):
                        text_val = obj["text"].strip()
                except ValueError:
                    pass
            elif content_type.lower().startswith("application/x-www-form-urlencoded"):
                form = urllib.parse.parse_qs(text_val)
                parts = [v for k in ("text", "url", "title") for v in form.get(k, []) if v.strip()]
                if parts:
                    text_val = "\n".join(parts)
            if text_val:
                dest = save_text(cfg, text_val)
                saved_paths.append(str(dest))
                kind = "text"

        if not saved_paths:
            if is_share_target:
                self._send(
                    400,
                    "text/html; charset=utf-8",
                    render_index(cfg, "Nothing received", auto_close=False),
                )
            else:
                self._send(400, "application/json", b'{"ok":false,"error":"empty payload"}')
            return

        if is_share_target:
            self._redirect(f"/?shared=1&kind={urllib.parse.quote(kind)}")
            return

        resp = {"ok": True, "kind": kind, "machine": cfg.machine_name, "saved": saved_paths}
        self._send(200, "application/json; charset=utf-8", json.dumps(resp).encode("utf-8"))


def run_server(config: Config) -> None:
    config.drop_dir.mkdir(parents=True, exist_ok=True)
    config.log_file.parent.mkdir(parents=True, exist_ok=True)
    render_icon_png(192, maskable=False)
    render_icon_png(192, maskable=True)
    server = TeneHTTPServer(config)
    msg = f"listening on http://{config.host}:{config.port} ({config.machine_name})"
    sys.stderr.write(f"[tene] {msg}\n")
    try:
        append_log(config.log_file, msg)
    except OSError:
        pass
    server.serve_forever()
