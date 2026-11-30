from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.server
import json
import pathlib
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

from . import __build__, __commit__, __version__
from .clipboard import append_log, looks_like_image, read_clipboard, save_file, save_image, save_text
from .config import Config, MachinePeer, load_config
from .web import build_manifest, build_sw_js, parse_multipart, render_index

ASSETS_DIR = pathlib.Path(__file__).resolve().parent / "assets"
MARS_MARK_BYTES = (ASSETS_DIR / "mars-mark.webp").read_bytes()
MARS_WORDMARK_BYTES = (ASSETS_DIR / "mars-wordmark.svg").read_bytes()
ICON_192_BYTES = (ASSETS_DIR / "icon-192.png").read_bytes()
ICON_512_BYTES = (ASSETS_DIR / "icon-512.png").read_bytes()
APPLE_ICON_BYTES = (ASSETS_DIR / "apple-touch-icon.png").read_bytes()
APP_CSS_BYTES = (ASSETS_DIR / "app.css").read_bytes()
APP_JS_BYTES = (ASSETS_DIR / "app.js").read_bytes()
MAX_UPLOAD_BYTES = 100 * 1024 * 1024


def _is_allowed_host(host: str, config: Config) -> bool:
    raw = host.strip().lower()
    if not raw:
        return True
    if raw.startswith("["):
        hostname = raw.split("]", 1)[0].lstrip("[")
    else:
        hostname = raw.split(":", 1)[0]
    allowed = {"localhost", "127.0.0.1", "::1", config.host.lower()}
    if config.tailscale_hostname:
        allowed.add(config.tailscale_hostname.lower())
    return hostname in allowed or hostname.endswith(".ts.net")


def _is_allowed_origin(origin: str, host: str, config: Config) -> bool:
    if not _is_allowed_host(host, config):
        return False
    if not origin:
        return True
    parsed = urllib.parse.urlparse(origin)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    origin_netloc = parsed.netloc.lower()
    host_netloc = host.strip().lower()
    if origin_netloc == host_netloc:
        return True
    origin_host = (parsed.hostname or "").lower()
    req_host = host_netloc.split(":")[0]
    return origin_host == req_host and parsed.scheme == "https"


def _looks_like_text(data: bytes) -> bool:
    if b"\x00" in data:
        return False
    try:
        data.decode("utf-8")
        return True
    except UnicodeDecodeError:
        return False


def _probe_peer(peer: MachinePeer) -> dict[str, object]:
    online = peer.current
    if not peer.current and peer.url.startswith(("http://", "https://")):
        try:
            req = urllib.request.Request(f"{peer.url.rstrip('/')}/healthz", method="GET")
            with urllib.request.urlopen(req, timeout=1.5) as resp:
                online = resp.status == 200
        except (OSError, urllib.error.URLError, ValueError):
            online = False
    return {
        "id": peer.id,
        "machine_name": peer.machine_name,
        "short_name": peer.short_name,
        "url": peer.url,
        "current": peer.current,
        "online": online,
    }


def _collect_peers(config: Config) -> list[dict[str, object]]:
    if not config.peers:
        return [
            {
                "id": "local",
                "machine_name": config.machine_name,
                "short_name": config.short_name,
                "url": f"https://{config.tailscale_hostname}" if config.tailscale_hostname else f"http://{config.host}:{config.port}",
                "current": True,
                "online": True,
            }
        ]
    with ThreadPoolExecutor(max_workers=min(8, len(config.peers))) as pool:
        return list(pool.map(_probe_peer, config.peers))


def _clip_signature(kind: str, value: bytes | str) -> tuple[str, str]:
    if kind == "text" and isinstance(value, str):
        return ("text", value.strip())
    if kind == "image" and isinstance(value, bytes):
        return ("image", hashlib.sha256(value).hexdigest())
    return ("empty", "")


class TeneHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, config: Config) -> None:
        self.config = config
        self._clip_lock = threading.Lock()
        self._stashed_clip: tuple[str, bytes | str] = ("empty", "")
        self._auto_sent_sig: tuple[str, str] | None = None
        super().__init__((config.host, config.port), TeneRequestHandler)

    def read_pullable_clipboard(self) -> tuple[str, bytes | str]:
        with self._clip_lock:
            kind, value = read_clipboard(self.config)
            if self._auto_sent_sig is not None:
                if _clip_signature(kind, value) == self._auto_sent_sig and self._stashed_clip[0] in ("text", "image"):
                    return self._stashed_clip
                self._stashed_clip = ("empty", "")
                self._auto_sent_sig = None
            return kind, value

    def apply_clipboard_drop(self, is_auto: bool, writer) -> tuple[str, list[str]]:
        with self._clip_lock:
            pre_clip: tuple[str, bytes | str] = ("empty", "")
            if is_auto:
                pre_clip = read_clipboard(self.config)
            kind, saved_paths = writer()
            if kind in ("text", "image"):
                if is_auto:
                    pre_sig = _clip_signature(*pre_clip)
                    if pre_clip[0] in ("text", "image") and pre_sig != self._auto_sent_sig:
                        self._stashed_clip = pre_clip
                    post_clip = read_clipboard(self.config)
                    post_sig = _clip_signature(*post_clip)
                    if post_sig == _clip_signature(*self._stashed_clip):
                        self._stashed_clip = ("empty", "")
                        self._auto_sent_sig = None
                    else:
                        self._auto_sent_sig = post_sig
                else:
                    self._stashed_clip = ("empty", "")
                    self._auto_sent_sig = None
            return kind, saved_paths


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

    def _handle_read(self, *, send_body: bool) -> None:
        cfg = self.server.config
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/manifest.json":
            self._send(200, "application/manifest+json; charset=utf-8", build_manifest(cfg), send_body=send_body)
            return
        if parsed.path == "/sw.js":
            self._send(200, "application/javascript; charset=utf-8", build_sw_js(), send_body=send_body)
            return
        if parsed.path == "/icon-192.png":
            self._send(200, "image/png", ICON_192_BYTES, send_body=send_body)
            return
        if parsed.path == "/icon-512.png":
            self._send(200, "image/png", ICON_512_BYTES, send_body=send_body)
            return
        if parsed.path == "/apple-touch-icon.png":
            self._send(200, "image/png", APPLE_ICON_BYTES, send_body=send_body)
            return
        if parsed.path == "/app.css":
            self._send(200, "text/css; charset=utf-8", APP_CSS_BYTES, send_body=send_body)
            return
        if parsed.path == "/app.js":
            self._send(200, "application/javascript; charset=utf-8", APP_JS_BYTES, send_body=send_body)
            return
        if parsed.path == "/mars-mark.webp":
            self._send(200, "image/webp", MARS_MARK_BYTES, send_body=send_body)
            return
        if parsed.path == "/mars-wordmark.svg":
            self._send(200, "image/svg+xml; charset=utf-8", MARS_WORDMARK_BYTES, send_body=send_body)
            return
        if parsed.path == "/clipboard":
            origin = self.headers.get("Origin", "")
            sec_site = self.headers.get("Sec-Fetch-Site", "").strip().lower()
            host_header = self.headers.get("X-Forwarded-Host") or self.headers.get("Host", "")
            if sec_site == "cross-site" or not _is_allowed_origin(origin, host_header, cfg):
                self._send(403, "application/json", b'{"ok":false,"error":"cross-origin request blocked"}', send_body=send_body)
                return
            kind, value = self.server.read_pullable_clipboard()
            if kind == "image" and isinstance(value, bytes):
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(value)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Tene-Kind", "image")
                self.end_headers()
                if send_body:
                    self.wfile.write(value)
                return
            if kind == "text" and isinstance(value, str):
                payload = {"ok": True, "kind": "text", "text": value, "machine": cfg.machine_name}
                self._send(200, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8"), send_body=send_body)
                return
            payload = {"ok": True, "kind": "empty", "machine": cfg.machine_name}
            self._send(200, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8"), send_body=send_body)
            return
        if parsed.path == "/peers":
            payload = {"ok": True, "machines": _collect_peers(cfg)}
            self._send(200, "application/json; charset=utf-8", json.dumps(payload).encode("utf-8"), send_body=send_body)
            return
        if parsed.path == "/healthz":
            payload = {
                "ok": True,
                "app": "tene",
                "version": __version__,
                "commit": __commit__,
                "build": __build__,
                "machine": cfg.machine_name,
                "short_name": cfg.short_name,
                "peer_count": len(cfg.peers),
            }
            self._send(200, "application/json", json.dumps(payload).encode("utf-8"), send_body=send_body)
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
        origin = self.headers.get("Origin", "")
        host_header = self.headers.get("X-Forwarded-Host") or self.headers.get("Host", "")
        if not _is_allowed_origin(origin, host_header, cfg):
            self._send(403, "application/json", b'{"ok":false,"error":"cross-origin request blocked"}')
            return
        query_params = urllib.parse.parse_qs(parsed.query)
        is_share_target = "share_target" in query_params
        is_auto = "auto" in query_params
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send(400, "application/json", b'{"ok":false,"error":"invalid content-length"}')
            return
        if length < 0:
            self._send(400, "application/json", b'{"ok":false,"error":"invalid content-length"}')
            return
        if length > MAX_UPLOAD_BYTES:
            self._send(413, "application/json", b'{"ok":false,"error":"payload too large"}')
            return
        body = self.rfile.read(length) if length > 0 else b""
        content_type = self.headers.get("Content-Type", "")

        def _write_drop() -> tuple[str, list[str]]:
            saved: list[str] = []
            drop_kind = "none"
            if content_type.lower().startswith("multipart/form-data"):
                files, texts = parse_multipart(body, content_type)
                for filename, part_ct, payload in files:
                    if looks_like_image(payload, part_ct, filename):
                        saved.append(str(save_image(cfg, payload, filename)))
                        drop_kind = "image"
                    elif _looks_like_text(payload) and part_ct.lower().startswith("text/"):
                        text_val = payload.decode("utf-8").strip()
                        if text_val:
                            saved.append(str(save_text(cfg, text_val)))
                            drop_kind = "text"
                    else:
                        saved.append(str(save_file(cfg, payload, filename)))
                        drop_kind = "file"
                if not saved and texts:
                    saved.append(str(save_text(cfg, "\n".join(texts))))
                    drop_kind = "text"
            elif looks_like_image(body, content_type):
                saved.append(str(save_image(cfg, body)))
                drop_kind = "image"
            elif not _looks_like_text(body):
                if body:
                    saved.append(str(save_file(cfg, body)))
                    drop_kind = "file"
            else:
                text_val = body.decode("utf-8").strip()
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
                    saved.append(str(save_text(cfg, text_val)))
                    drop_kind = "text"
            return drop_kind, saved

        try:
            kind, saved_paths = self.server.apply_clipboard_drop(is_auto, _write_drop)
        except OSError as exc:
            err = json.dumps({"ok": False, "error": f"storage error: {exc.strerror or exc}"}).encode("utf-8")
            self._send(500, "application/json; charset=utf-8", err)
            return

        if not saved_paths:
            if is_share_target:
                self._send(400, "text/html; charset=utf-8", render_index(cfg, "Nothing received"))
            else:
                self._send(400, "application/json", b'{"ok":false,"error":"empty payload"}')
            return

        if is_share_target:
            self._send(
                200,
                "text/html; charset=utf-8",
                render_index(cfg, f"Sent {kind} to {cfg.machine_name} clipboard!", auto_close=True),
            )
            return

        resp = {"ok": True, "kind": kind, "machine": cfg.machine_name, "saved": saved_paths}
        self._send(200, "application/json; charset=utf-8", json.dumps(resp).encode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    cfg = load_config()
    if args and args[0] == "status":
        print(
            json.dumps(
                {
                    "app": "tene",
                    "version": __version__,
                    "commit": __commit__,
                    "build": __build__,
                    "machine_name": cfg.machine_name,
                    "short_name": cfg.short_name,
                    "listen": f"http://{cfg.host}:{cfg.port}",
                    "drop_dir": str(cfg.drop_dir),
                    "log_file": str(cfg.log_file),
                    "history_file": str(cfg.history_file),
                    "tailscale_hostname": cfg.tailscale_hostname,
                    "config_file": cfg.config_file,
                },
                indent=2,
            )
        )
        return 0
    cfg.drop_dir.mkdir(parents=True, exist_ok=True)
    cfg.log_file.parent.mkdir(parents=True, exist_ok=True)
    server = TeneHTTPServer(cfg)
    msg = f"listening on http://{cfg.host}:{cfg.port} ({cfg.machine_name})"
    sys.stderr.write(f"[tene] {msg}\n")
    try:
        append_log(cfg.log_file, msg)
    except OSError:
        pass
    server.serve_forever()
    return 0
