from __future__ import annotations

import email.parser
import email.policy
import html
import json

from . import __version__
from .clipboard import looks_like_image
from .config import Config

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <defs>
    <radialGradient id="tene-bg" cx="50%" cy="22%" r="78%">
      <stop offset="0%" stop-color="#260911"/>
      <stop offset="55%" stop-color="#0b0c15"/>
      <stop offset="100%" stop-color="#06070d"/>
    </radialGradient>
    <linearGradient id="tene-ember" x1="120" y1="120" x2="392" y2="392" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ff5b45"/>
      <stop offset="48%" stop-color="#e63a2e"/>
      <stop offset="100%" stop-color="#b11226"/>
    </linearGradient>
    <linearGradient id="tene-orbit" x1="60" y1="340" x2="452" y2="200" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#e63a2e" stop-opacity="0.95"/>
      <stop offset="55%" stop-color="#b11226" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#f4efe9" stop-opacity="0.22"/>
    </linearGradient>
    <linearGradient id="tene-ink" x1="256" y1="120" x2="256" y2="400" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ffffff"/>
      <stop offset="100%" stop-color="#e6ddd4"/>
    </linearGradient>
  </defs>
  <rect width="512" height="512" rx="112" fill="url(#tene-bg)"/>
  <rect x="24" y="24" width="464" height="464" rx="92" fill="none" stroke="rgba(230,58,46,0.34)" stroke-width="6"/>
  <ellipse cx="256" cy="274" rx="194" ry="74" transform="rotate(-14 256 274)" fill="none" stroke="url(#tene-orbit)" stroke-width="18" stroke-linecap="round"/>
  <path d="M256 156v164" stroke="url(#tene-ember)" stroke-width="46" stroke-linecap="round"/>
  <path d="M202 276l54 56 54-56" fill="none" stroke="url(#tene-ember)" stroke-width="34" stroke-linecap="round" stroke-linejoin="round"/>
  <path d="M132 148h248" stroke="url(#tene-ink)" stroke-width="46" stroke-linecap="round"/>
  <path d="M168 386h176" stroke="url(#tene-ink)" stroke-width="26" stroke-linecap="round" opacity="0.9"/>
  <circle cx="424" cy="222" r="20" fill="#e63a2e"/>
  <circle cx="424" cy="222" r="8" fill="#ffd6cf"/>
</svg>
"""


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
        "display": "standalone",
        "background_color": "#06070d",
        "theme_color": "#06070d",
        "icons": [
            {"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any maskable"}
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
  <meta name="theme-color" content="#06070d">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
  <meta name="apple-mobile-web-app-title" content="{html.escape(config.short_name)}">
  <link rel="manifest" href="/manifest.json">
  <link rel="icon" href="/icon.svg" type="image/svg+xml">
  <link rel="apple-touch-icon" href="/icon.svg">
  <title>{html.escape(config.short_name)} — {html.escape(config.machine_name)}</title>
  <style>
    :root {{
      color-scheme: dark;
      --bg: #06070d;
      --bg-2: #0a0b14;
      --surface: rgba(20, 22, 34, 0.78);
      --surface-2: rgba(28, 30, 46, 0.72);
      --border: rgba(244, 239, 233, 0.12);
      --border-hi: rgba(230, 58, 46, 0.48);
      --text: #f4efe9;
      --text-dim: #9ca0b4;
      --crimson: #b11226;
      --ember: #e63a2e;
    }}
    * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
    body {{
      margin: 0; padding: 20px;
      font-family: "Space Grotesk", "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background:
        radial-gradient(circle at 18% 0%, rgba(230, 58, 46, 0.18), transparent 46%),
        radial-gradient(circle at 86% 14%, rgba(177, 18, 38, 0.14), transparent 42%),
        var(--bg);
      color: var(--text);
      display: flex; flex-direction: column; gap: 16px;
      min-height: 100dvh; max-width: 480px; margin-inline: auto;
    }}
    header {{
      display: flex; align-items: center; justify-content: space-between; gap: 12px;
      padding: 12px 14px; border-radius: 16px;
      background: var(--surface); border: 1px solid var(--border);
    }}
    .brand {{ display: flex; align-items: center; gap: 12px; min-width: 0; }}
    .brand-mark {{
      height: 32px; width: auto; flex-shrink: 0;
      filter: drop-shadow(0 0 12px rgba(230, 58, 46, 0.45));
    }}
    .brand-text {{ min-width: 0; }}
    .eyebrow {{
      font-size: 10px; font-weight: 700; letter-spacing: 0.14em;
      text-transform: uppercase; color: var(--ember); line-height: 1.1;
    }}
    h1 {{
      font-size: 19px; margin: 2px 0 0; font-weight: 700; color: var(--text);
      letter-spacing: -0.01em; line-height: 1.15;
    }}
    .sub {{
      font-size: 12px; color: var(--text-dim); margin-top: 2px;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .btn-sm {{
      padding: 8px 12px; border-radius: 10px; border: 1px solid var(--border);
      background: var(--surface-2); color: var(--text); font-size: 12px; font-weight: 600;
      cursor: pointer; white-space: nowrap; flex-shrink: 0;
    }}
    .btn-sm:hover {{ border-color: var(--border-hi); }}
    .btn {{
      display: flex; align-items: center; justify-content: center; gap: 10px;
      width: 100%; padding: 20px 18px; border-radius: 16px; border: none;
      font-size: 17px; font-weight: 700; cursor: pointer;
      transition: transform 0.08s ease, border-color 0.15s ease, opacity 0.15s ease;
    }}
    .btn:active, .btn-sm:active {{ transform: scale(0.98); }}
    .btn-primary {{
      background: linear-gradient(135deg, var(--ember), var(--crimson));
      color: var(--text);
      box-shadow: 0 10px 26px rgba(177, 18, 38, 0.36), 0 0 0 1px rgba(255, 255, 255, 0.16) inset;
    }}
    .btn-secondary {{
      background: var(--surface); color: var(--text); border: 1px solid var(--border);
    }}
    .btn-secondary:hover {{ border-color: var(--border-hi); }}
    textarea {{
      width: 100%; min-height: 92px; padding: 14px; border-radius: 14px;
      border: 1px solid var(--border); background: var(--bg-2); color: var(--text);
      font-size: 16px; resize: vertical; font-family: inherit;
    }}
    textarea:focus {{ outline: none; border-color: var(--border-hi); }}
    .banner {{
      padding: 15px; border-radius: 14px; font-weight: 700; font-size: 15px;
      text-align: center;
    }}
    .banner.ok {{ background: rgba(16, 185, 129, 0.14); color: #d1fae5; border: 1px solid rgba(16, 185, 129, 0.45); }}
    .banner.err {{ background: rgba(230, 58, 46, 0.16); color: #fee2e2; border: 1px solid var(--border-hi); }}
    .card {{
      padding: 14px; border-radius: 14px; background: var(--surface);
      border: 1px solid var(--border); font-size: 13px; color: var(--text-dim); line-height: 1.5;
    }}
    .card strong {{ color: var(--text); }}
    .card code {{ color: #ff7b6b; word-break: break-all; font-family: "JetBrains Mono", ui-monospace, monospace; font-size: 12px; }}
    input[type="file"] {{ display: none; }}
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <img class="brand-mark" src="/mars-mark.webp" alt="Mars Software">
      <div class="brand-text">
        <div class="eyebrow">Mars Software</div>
        <h1>{html.escape(config.short_name)}</h1>
        <div class="sub">{html.escape(config.machine_name)} • v{html.escape(__version__)}</div>
      </div>
    </div>
    <button class="btn-sm" id="updateBtn" type="button">Update</button>
  </header>

  <div id="status">{banner_html}</div>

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
    • <strong>Android:</strong> Tap Chrome menu ⋮ → <em>Add to Home screen / Install app</em>. Then in any screenshot or app, tap <strong>Share → {html.escape(config.short_name)}</strong>.<br>
    • <strong>iOS:</strong> In Apple <em>Shortcuts</em>, create a shortcut named <strong>{html.escape(config.short_name)}</strong> with <em>Show in Share Sheet</em> enabled and 1 action:<br>
    <code>Get Contents of URL</code> → <code id="dropUrl">/drop</code> (Method: <code>POST</code>, Request Body: <code>File</code> → <code>Shortcut Input</code>).
  </div>

  <script>
    const MACHINE_NAME = {machine_js};
    const APP_VERSION = {version_js};
    if ('serviceWorker' in navigator) {{
      navigator.serviceWorker.register('/sw.js').then((r) => r.update().catch(() => {{}})).catch(() => {{}});
    }}
    document.getElementById('dropUrl').textContent = location.origin + '/drop';
    const statusEl = document.getElementById('status');
    function showStatus(msg, ok = true) {{
      statusEl.textContent = '';
      const div = document.createElement('div');
      div.className = 'banner ' + (ok ? 'ok' : 'err');
      div.textContent = msg;
      statusEl.appendChild(div);
    }}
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
          showStatus('Tap the button once to grant clipboard permission (' + err.message + ')', false);
        }}
      }}
      return false;
    }}
    document.getElementById('pasteBtn').addEventListener('click', () => readAndSendClipboard(false));
    window.addEventListener('focus', () => readAndSendClipboard(true));
    document.addEventListener('visibilitychange', () => {{
      if (document.visibilityState === 'visible') readAndSendClipboard(true);
    }});
    if (!params.has('share_target') && !params.has('updated')) {{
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
