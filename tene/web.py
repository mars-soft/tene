from __future__ import annotations

import email.parser
import email.policy
import functools
import html
import json
import math
import struct
import zlib

from . import __version__
from .clipboard import looks_like_image
from .config import Config

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <rect width="512" height="512" rx="112" fill="#0f172a"/>
  <rect x="36" y="36" width="440" height="440" rx="88" fill="none" stroke="#38bdf8" stroke-width="16" opacity="0.35"/>
  <path d="M256 112v200m0 0l-76-76m76 76l76-76" stroke="#38bdf8" stroke-width="40" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
  <path d="M128 368h256" stroke="#e2e8f0" stroke-width="40" stroke-linecap="round"/>
</svg>
"""


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)


def _dist_seg(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx, vy = bx - ax, by - ay
    denom = vx * vx + vy * vy
    t = 0.0 if denom == 0.0 else max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / denom))
    return math.hypot(px - (ax + t * vx), py - (ay + t * vy))


def _sd_round_rect(px: float, py: float, half: float, radius: float) -> float:
    qx = abs(px - 256.0) - (half - radius)
    qy = abs(py - 256.0) - (half - radius)
    return math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - radius


@functools.lru_cache(maxsize=4)
def render_icon_png(size: int) -> bytes:
    bg = (15, 23, 42, 255)
    ring = (29, 82, 113, 255)
    cyan = (56, 189, 248, 255)
    light = (226, 232, 240, 255)
    scale = 512.0 / float(size)
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        v = (y + 0.5) * scale
        for x in range(size):
            u = (x + 0.5) * scale
            color = bg
            if abs(_sd_round_rect(u, v, 220.0, 88.0)) <= 8.0:
                color = ring
            if _dist_seg(u, v, 128.0, 368.0, 384.0, 368.0) <= 20.0:
                color = light
            elif (
                _dist_seg(u, v, 256.0, 112.0, 256.0, 312.0) <= 20.0
                or _dist_seg(u, v, 256.0, 312.0, 180.0, 236.0) <= 20.0
                or _dist_seg(u, v, 256.0, 312.0, 332.0, 236.0) <= 20.0
            ):
                color = cyan
            rows.extend(color)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    idat = zlib.compress(bytes(rows), level=6)
    return b"\x89PNG\r\n\x1a\n" + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def build_sw_js() -> bytes:
    script = f"""const TENE_VERSION = {json.dumps(__version__)};
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {{
  e.respondWith(fetch(e.request));
}});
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
        "background_color": "#0f172a",
        "theme_color": "#0f172a",
        "icons": [
            {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
            {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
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
                        "accept": [
                            "image/*",
                            "text/plain",
                            ".png",
                            ".jpg",
                            ".jpeg",
                            ".webp",
                            ".gif",
                            ".heic",
                            ".txt",
                        ],
                    }
                ],
            },
        },
    }
    return json.dumps(manifest, indent=2).encode("utf-8")


def render_index(config: Config, status_banner: str = "", auto_close: bool = False) -> bytes:
    banner_html = f'<div class="banner ok">{html.escape(status_banner)}</div>' if status_banner else ""
    auto_close_js = (
        "setTimeout(() => { try { window.close(); } catch (e) {} if (history.length > 1) { history.back(); } }, 450);"
        if auto_close
        else ""
    )
    machine_js = json.dumps(config.machine_name)
    version_js = json.dumps(__version__)
    page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
  <meta name="theme-color" content="#0f172a">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
  <meta name="apple-mobile-web-app-title" content="{html.escape(config.short_name)}">
  <link rel="manifest" href="/manifest.json">
  <link rel="icon" href="/icon-192.png" sizes="192x192" type="image/png">
  <link rel="icon" href="/icon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="/icon-192.png">
  <title>{html.escape(config.short_name)} — {html.escape(config.machine_name)}</title>
  <style>
    :root {{ color-scheme: dark; }}
    * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
    body {{
      margin: 0; padding: 20px;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #0f172a; color: #f8fafc;
      display: flex; flex-direction: column; gap: 16px;
      min-height: 100dvh; max-width: 480px; margin-inline: auto;
    }}
    header {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
    h1 {{ font-size: 20px; margin: 0; font-weight: 700; color: #38bdf8; }}
    .sub {{ font-size: 13px; color: #94a3b8; margin-top: 2px; }}
    .btn-sm {{
      padding: 8px 12px; border-radius: 10px; border: 1px solid #334155;
      background: #1e293b; color: #cbd5e1; font-size: 13px; font-weight: 600;
      cursor: pointer; white-space: nowrap;
    }}
    .btn {{
      display: flex; align-items: center; justify-content: center; gap: 10px;
      width: 100%; padding: 22px 18px; border-radius: 16px; border: none;
      font-size: 18px; font-weight: 700; cursor: pointer;
      transition: transform 0.08s ease, opacity 0.15s ease;
    }}
    .btn:active, .btn-sm:active {{ transform: scale(0.98); }}
    .btn-primary {{ background: #38bdf8; color: #0f172a; }}
    .btn-secondary {{ background: #1e293b; color: #f8fafc; border: 1px solid #334155; }}
    .btn-install {{ background: #0c4a6e; color: #e0f2fe; border: 1px solid #38bdf8; display: none; }}
    textarea {{
      width: 100%; min-height: 92px; padding: 14px; border-radius: 14px;
      border: 1px solid #334155; background: #1e293b; color: #f8fafc;
      font-size: 16px; resize: vertical;
    }}
    .banner {{
      padding: 16px; border-radius: 14px; font-weight: 700; font-size: 16px;
      text-align: center;
    }}
    .banner.ok {{ background: #065f46; color: #ecfdf5; border: 1px solid #10b981; }}
    .banner.err {{ background: #7f1d1d; color: #fef2f2; border: 1px solid #ef4444; }}
    .card {{
      padding: 14px; border-radius: 14px; background: #1e293b;
      border: 1px solid #334155; font-size: 13px; color: #cbd5e1; line-height: 1.5;
    }}
    .card code {{ color: #38bdf8; word-break: break-all; }}
    input[type="file"] {{ display: none; }}
  </style>
</head>
<body>
  <header>
    <div>
      <h1>{html.escape(config.short_name)}</h1>
      <div class="sub">Target: {html.escape(config.machine_name)} • v{html.escape(__version__)}</div>
    </div>
    <button class="btn-sm" id="updateBtn" type="button">Update</button>
  </header>

  <div id="status">{banner_html}</div>

  <button class="btn btn-install" id="installBtn" type="button">
    Install App (Adds to Share Sheet)
  </button>

  <button class="btn btn-primary" id="pasteBtn" type="button">
    Send Phone Clipboard Now (1-Tap)
  </button>

  <label class="btn btn-secondary" for="fileInput">
    Pick Screenshot / Image
  </label>
  <input id="fileInput" type="file" accept="image/*,*/*" multiple>

  <form id="textForm" style="display:flex;flex-direction:column;gap:10px;">
    <textarea id="textInput" placeholder="Or paste/type text or URL here..."></textarea>
    <button class="btn btn-secondary" type="submit">Send Text</button>
  </form>

  <div class="card">
    <strong>1-Tap Share Sheet Setup:</strong><br>
    • <strong>Android:</strong> Tap <em>Install App</em> above (or Chrome menu ⋮ → <em>Install app</em>). Android adds <strong>{html.escape(config.short_name)}</strong> to your Share sheet automatically.<br>
    • <strong>iOS:</strong> In Apple <em>Shortcuts</em>, create a shortcut named <strong>{html.escape(config.short_name)}</strong> with <em>Show in Share Sheet</em> enabled and 1 action:<br>
    <code>Get Contents of URL</code> → <code id="dropUrl">/drop</code> (Method: <code>POST</code>, Request Body: <code>File</code> → <code>Shortcut Input</code>).
  </div>

  <script>
    const MACHINE_NAME = {machine_js};
    const APP_VERSION = {version_js};
    let deferredInstallPrompt = null;
    if ('serviceWorker' in navigator) {{
      navigator.serviceWorker.register('/sw.js').then((r) => r.update().catch(() => {{}})).catch(() => {{}});
    }}
    document.getElementById('dropUrl').textContent = location.origin + '/drop';
    const statusEl = document.getElementById('status');
    const installBtn = document.getElementById('installBtn');
    function showStatus(msg, ok = true) {{
      statusEl.textContent = '';
      const div = document.createElement('div');
      div.className = 'banner ' + (ok ? 'ok' : 'err');
      div.textContent = msg;
      statusEl.appendChild(div);
    }}
    window.addEventListener('beforeinstallprompt', (e) => {{
      e.preventDefault();
      deferredInstallPrompt = e;
      installBtn.style.display = 'flex';
    }});
    window.addEventListener('appinstalled', () => {{
      deferredInstallPrompt = null;
      installBtn.style.display = 'none';
      showStatus('Installed! Ready in your Share sheet.');
    }});
    installBtn.addEventListener('click', async () => {{
      if (!deferredInstallPrompt) return;
      deferredInstallPrompt.prompt();
      await deferredInstallPrompt.userChoice;
      deferredInstallPrompt = null;
      installBtn.style.display = 'none';
    }});
    document.getElementById('updateBtn').addEventListener('click', async () => {{
      showStatus('Updating...');
      try {{
        if ('serviceWorker' in navigator) {{
          const regs = await navigator.serviceWorker.getRegistrations();
          await Promise.all(regs.map((r) => r.update().catch(() => {{}})));
        }}
        if (window.caches && caches.keys) {{
          const keys = await caches.keys();
          await Promise.all(keys.map((k) => caches.delete(k)));
        }}
        const res = await fetch('/healthz?t=' + Date.now(), {{ cache: 'no-store' }});
        const data = await res.json();
        const ver = (data && data.version) ? data.version : APP_VERSION;
        location.replace('/?updated=' + encodeURIComponent(ver) + '&t=' + Date.now());
      }} catch (err) {{
        showStatus('Update failed: ' + err.message, false);
      }}
    }});
    const params = new URLSearchParams(location.search);
    if (params.has('updated')) {{
      showStatus('Updated to v' + (params.get('updated') || APP_VERSION));
      history.replaceState(null, '', '/');
    }}
    async function sendBlob(blob, filename) {{
      showStatus('Sending...');
      const fd = new FormData();
      fd.append('file', blob, filename || 'clipboard.png');
      const res = await fetch('/drop', {{ method: 'POST', body: fd }});
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || 'Upload failed');
      showStatus('Copied to ' + MACHINE_NAME + ' clipboard!');
    }}
    async function sendText(text) {{
      showStatus('Sending...');
      const res = await fetch('/drop', {{
        method: 'POST',
        headers: {{ 'Content-Type': 'text/plain; charset=utf-8' }},
        body: text
      }});
      const data = await res.json();
      if (!res.ok || !data.ok) throw new Error(data.error || 'Send failed');
      showStatus('Copied text to ' + MACHINE_NAME + ' clipboard!');
    }}
    let lastAutoSentText = '';
    async function readAndSendClipboard(isAuto = false) {{
      try {{
        if (navigator.clipboard && navigator.clipboard.read) {{
          const items = await navigator.clipboard.read();
          for (const item of items) {{
            const imgType = item.types.find(t => t.startsWith('image/'));
            if (imgType) {{
              const blob = await item.getType(imgType);
              await sendBlob(blob, 'clipboard.' + (imgType.split('/')[1] || 'png'));
              return true;
            }}
          }}
        }}
        const text = await navigator.clipboard.readText();
        if (text && text.trim()) {{
          if (isAuto && text === lastAutoSentText) return false;
          lastAutoSentText = text;
          await sendText(text);
          return true;
        }}
        if (!isAuto) showStatus('Clipboard is empty', false);
      }} catch (err) {{
        if (!isAuto) {{
          showStatus('Tap the blue button once to grant clipboard permission (' + err.message + ')', false);
        }}
      }}
      return false;
    }}
    document.getElementById('pasteBtn').addEventListener('click', () => readAndSendClipboard(false));
    window.addEventListener('focus', () => readAndSendClipboard(true));
    document.addEventListener('visibilitychange', () => {{
      if (document.visibilityState === 'visible') readAndSendClipboard(true);
    }});
    if (!params.has('share_target') && !params.has('shared') && !params.has('updated')) {{
      setTimeout(() => readAndSendClipboard(true), 120);
    }}
    document.getElementById('fileInput').addEventListener('change', async (e) => {{
      const files = Array.from(e.target.files || []);
      if (!files.length) return;
      try {{
        for (const f of files) await sendBlob(f, f.name);
        e.target.value = '';
      }} catch (err) {{
        showStatus(err.message, false);
      }}
    }});
    document.getElementById('textForm').addEventListener('submit', async (e) => {{
      e.preventDefault();
      const val = document.getElementById('textInput').value;
      if (!val.trim()) return;
      try {{
        await sendText(val);
        document.getElementById('textInput').value = '';
      }} catch (err) {{
        showStatus(err.message, false);
      }}
    }});
    document.addEventListener('paste', async (e) => {{
      const items = Array.from((e.clipboardData || {{}}).items || []);
      for (const item of items) {{
        if (item.type.startsWith('image/')) {{
          e.preventDefault();
          await sendBlob(item.getAsFile(), 'pasted.png');
          return;
        }}
      }}
    }});
    {auto_close_js}
  </script>
</body>
</html>
"""
    return page.encode("utf-8")
