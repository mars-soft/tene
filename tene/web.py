from __future__ import annotations

import email.parser
import email.policy
import html
import json
import pathlib

from . import __version__
from .clipboard import looks_like_image
from .config import Config

INDEX_TEMPLATE = (pathlib.Path(__file__).resolve().parent / "assets" / "index.html").read_text(
    encoding="utf-8"
)


def build_sw_js() -> bytes:
    script = f"""const TENE_VERSION = {json.dumps(__version__)};
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', () => {{}});
"""
    return script.encode("utf-8")


def parse_multipart(body: bytes, content_type: str) -> tuple[list[tuple[str, str, bytes]], list[str]]:
    header_bytes = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = email.parser.BytesParser(policy=email.policy.default).parsebytes(header_bytes + body)
    files: list[tuple[str, str, bytes]] = []
    texts: list[str] = []
    if not msg.is_multipart():
        return files, texts
    for part in msg.iter_parts():
        part_ct = part.get_content_type()
        filename = part.get_filename() or ""
        name = part.get_param("name", header="content-disposition") or ""
        payload = part.get_payload(decode=True) or b""
        if not payload:
            continue
        if filename or looks_like_image(payload, part_ct, filename):
            files.append((filename or name or "upload", part_ct, payload))
        else:
            try:
                val = payload.decode("utf-8").strip()
                if val:
                    texts.append(val)
            except UnicodeDecodeError:
                files.append((name or "upload.bin", part_ct, payload))
    return files, texts


def build_manifest(config: Config) -> bytes:
    manifest = {
        "id": "/",
        "name": f"{config.short_name} ({config.machine_name})",
        "short_name": config.short_name,
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "background_color": "#06070d",
        "theme_color": "#06070d",
        "icons": [
            {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "share_target": {
            "action": "/drop?share_target=1",
            "method": "POST",
            "enctype": "multipart/form-data",
            "params": {
                "title": "title",
                "text": "text",
                "url": "url",
                "files": [
                    {
                        "name": "file",
                        "accept": ["image/*", "text/*", "*/*"],
                    }
                ],
            },
        },
    }
    return json.dumps(manifest, indent=2).encode("utf-8")


def render_index(config: Config, status_banner: str = "", auto_close: bool = False) -> bytes:
    banner_html = f'<div class="toast ok">{html.escape(status_banner)}</div>' if status_banner else ""
    auto_close_js = (
        "setTimeout(() => { try { window.close(); } catch (e) {} if (history.length > 1) { history.back(); } }, 450);"
        if auto_close
        else ""
    )
    page = (
        INDEX_TEMPLATE.replace("__SHORT_NAME__", html.escape(config.short_name))
        .replace("__MACHINE_NAME__", html.escape(config.machine_name))
        .replace("__VERSION__", html.escape(__version__))
        .replace("__BANNER_HTML__", banner_html)
        .replace("__MACHINE_JS__", json.dumps(config.machine_name))
        .replace("__VERSION_JS__", json.dumps(__version__))
        .replace("__AUTO_CLOSE_JS__", auto_close_js)
    )
    return page.encode("utf-8")
