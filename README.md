<p align="center">
  <img src="tene/assets/icon-192.png" alt="Tene icon" width="96" height="96">
</p>

<h1 align="center">Tene</h1>

<p align="center">
  <strong>Instant 2-way clipboard, screenshot, and file bridge between your phone and desktop.</strong><br>
  Zero-dependency Python server · Mobile-first PWA · Linux, macOS, and Windows · Private over Tailscale HTTPS
</p>

<p align="center">
  <img src="docs/media/hero-mobile.png" alt="Tene mobile 2x2 action grid" width="235">&nbsp;&nbsp;&nbsp;
  <img src="docs/media/hero-desktop.png" alt="Tene desktop web interface" width="600">
</p>

---

## Feature Walkthroughs

### 1. Instant 2-Way Clipboard Sync

<table>
  <tr>
    <td width="300" align="center">
      <img src="docs/media/demo-clipboard-sync.gif" alt="2-way clipboard sync demo" width="270">
    </td>
    <td valign="top">
      <p><strong>Phone → Desktop (Automatic &amp; One-Tap)</strong></p>
      <ul>
        <li>Opening or returning to Tene on your phone automatically reads your phone clipboard (text or image) and copies it directly onto the connected desktop clipboard.</li>
        <li>Tap <strong>Send Clipboard</strong> anytime to push manually.</li>
      </ul>
      <p><strong>Desktop → Phone (Pull Without Losing Your Desktop Clipboard)</strong></p>
      <ul>
        <li>Right before an automatic open/focus send (<code>POST /drop?auto=1</code>) overwrites the desktop clipboard, Tene snapshots the desktop's existing clipboard in memory.</li>
        <li>Tapping <strong>Pull Clipboard</strong> (<code>GET /clipboard</code>) copies that preserved desktop clipboard straight onto your phone clipboard in one tap — and confirms with a single toast.</li>
        <li>As soon as you copy something new on the desktop (or send manually), <strong>Pull Clipboard</strong> returns the fresh desktop clipboard instead.</li>
        <li>Pulled content is tracked on the client so refocusing the app never bounces it back to the desktop.</li>
      </ul>
    </td>
  </tr>
</table>

### 2. Paste Text, Photos, Files &amp; Drag-and-Drop

<table>
  <tr>
    <td width="300" align="center">
      <img src="docs/media/demo-send-media.gif" alt="Paste text, upload image and file, drag-and-drop demo" width="270">
    </td>
    <td valign="top">
      <ul>
        <li><strong>Paste Text</strong> toggles a focused composer drawer for typing or pasting notes, links, and snippets (<code>Ctrl+Enter</code> / <code>Cmd+Enter</code> to send). Text is copied to the desktop clipboard and logged to <code>history.log</code>.</li>
        <li><strong>Image or File</strong> accepts photos, screenshots, and arbitrary files:
          <ul>
            <li><strong>Images</strong> (PNG, JPEG, WebP, GIF, BMP, HEIC/AVIF) are saved to <code>drop_dir</code>, automatically converted to PNG when needed, copied directly to the desktop OS clipboard, and trigger a native desktop notification.</li>
            <li><strong>Documents &amp; binary files</strong> (PDFs, archives, etc.) are saved safely to <code>drop_dir</code> with sanitized filenames without overwriting your desktop clipboard.</li>
          </ul>
        </li>
        <li><strong>Drag-and-Drop &amp; Paste</strong>: drop files anywhere on the browser window or press <code>Ctrl+V</code> / <code>Cmd+V</code> with an image on the clipboard to send immediately.</li>
      </ul>
    </td>
  </tr>
</table>

### 3. Multi-Machine Switcher &amp; Phone Share Sheet

<table>
  <tr>
    <td width="300" align="center">
      <img src="docs/media/demo-machines-setup.gif" alt="Machine switcher and share sheet setup demo" width="270">
    </td>
    <td valign="top">
      <ul>
        <li><strong>Live Machine Switcher</strong>: tap the status pill next to the title to probe every machine defined in your shared <code>config.json</code> via <code>GET /peers</code>, view live online/offline indicators, and jump between machines in one tap.</li>
        <li><strong>Android Share Sheet (WebAPK)</strong>: install Tene from Chrome (⋮ → <em>Install app</em>) to register it as a native Android share target for images, videos, audio, text, links, and files. Long-press <strong>Tene</strong> in the Share Sheet and tap <strong>Pin</strong> to keep it at the top.</li>
        <li><strong>iOS Share Sheet (Shortcuts)</strong>: expand <strong>Share Sheet &amp; Phone Setup</strong> and tap <strong>Copy</strong> to grab your <code>/drop</code> endpoint for a one-action iOS Shortcut.</li>
        <li><strong>Build Stamp &amp; Automatic Update</strong>: the top bar displays the installed short git commit hash. On open and on return to the app, the page compares its build with the server and reloads when the server has a new build. <strong>Update</strong> does the same reload on demand.</li>
      </ul>
    </td>
  </tr>
</table>

---

## Interface Gallery

<table>
  <tr>
    <td align="center" width="25%">
      <img src="docs/media/screen-machines.png" alt="Multi-machine peer switcher" width="190"><br>
      <sub><strong>Machine Switcher</strong><br>Live peer health &amp; one-tap jump</sub>
    </td>
    <td align="center" width="25%">
      <img src="docs/media/screen-composer.png" alt="Paste Text drawer" width="190"><br>
      <sub><strong>Paste Text Drawer</strong><br>Collapsible note &amp; link composer</sub>
    </td>
    <td align="center" width="25%">
      <img src="docs/media/screen-setup.png" alt="Share Sheet and Phone Setup" width="190"><br>
      <sub><strong>Phone Setup</strong><br>Android WebAPK &amp; iOS Shortcuts</sub>
    </td>
    <td align="center" width="25%">
      <img src="docs/media/screen-drag-drop.png" alt="Full-window drag-and-drop overlay" width="260"><br>
      <sub><strong>Drag-and-Drop</strong><br>Full-viewport file drop target</sub>
    </td>
  </tr>
</table>

---

## How It Works Under the Hood

| Platform | Clipboard Write &amp; Read | Image Conversion | Desktop Notifications | Service Manager |
| --- | --- | --- | --- | --- |
| **Linux** | Wayland (`wl-copy` / `wl-paste`), X11 (`xclip`) | `magick` / `convert` / `ffmpeg` | `notify-send` | `systemd --user` (`tene.service`) |
| **macOS** | `pbcopy` / `pbpaste` / `osascript` (`PNGf`) | `sips` | `osascript` notification | `launchd` (`dev.tene.server.plist`) |
| **Windows** | PowerShell STA `System.Windows.Forms.Clipboard` | `System.Drawing` | Tray balloon notification | Startup `Tene.vbs` |

### Security Model
- **Loopback by default**: binds to `127.0.0.1` so nothing is exposed to public LANs; pair with `tailscale serve` for private, automatic HTTPS certificates across your tailnet.
- **Origin &amp; DNS-rebinding guards**: `POST /drop` validates `Host`, `X-Forwarded-Host`, and `Origin` against loopback and configured `*.ts.net` hosts, and `GET /clipboard` additionally blocks `Sec-Fetch-Site: cross-site`, rejecting cross-origin or cross-site requests with `403`.
- **Upload bounds &amp; safe storage**: enforces a 100 MiB upload limit (`413`), sanitizes uploaded filenames, and never executes received files.

---

## Quick Start

### 1. Install on Each Desktop

**Linux / macOS:**
```bash
./install.sh --service
```

**Windows (PowerShell):**
```powershell
.\install.ps1 -Service
```

Both installers copy `tene` into your user prefix, stamp the short git commit into `BUILD_COMMIT`, and register the background service.

### 2. Configure Machines (`config.json`)

Copy [config.example.json](config.example.json) to `~/.config/tene/config.json` (Linux/macOS) or `%APPDATA%\tene\config.json` (Windows). The same file works on every machine — Tene matches the local hostname automatically and lists the rest in the peer switcher:

```json
{
  "host": "127.0.0.1",
  "port": 8787,
  "drop_dir": "~/Pictures/Tene",
  "machines": {
    "desktop": {
      "hostname": "my-desktop",
      "machine_name": "Workstation",
      "short_name": "Tene",
      "port": 8787,
      "tailscale_hostname": "workstation.example.ts.net"
    },
    "laptop": {
      "hostname": "my-laptop",
      "machine_name": "Laptop",
      "short_name": "Tene",
      "port": 8787,
      "tailscale_hostname": "laptop.example.ts.net"
    }
  }
}
```

### 3. Expose Over Tailscale HTTPS

```bash
tailscale serve --bg http://127.0.0.1:8787
```

Open `https://<your-machine>.<your-tailnet>.ts.net` on your phone:
- **Android**: Chrome menu ⋮ → **Install app** (creates a WebAPK registered in Android's Share Sheet). Long-press **Tene** in the Share Sheet → **Pin** to keep it at the top.
- **iOS**: In **Shortcuts**, add **Get Contents of URL** (`POST`, Request Body **File** → *Shortcut Input*) pointing to `https://<your-machine>.<your-tailnet>.ts.net/drop` and enable **Show in Share Sheet**.

---

## HTTP API

| Route | Method | Description |
| --- | --- | --- |
| `/` | `GET` | Mobile-first PWA interface |
| `/drop` | `POST` | Receive text (`text/plain`, JSON, form) or files/images (`multipart/form-data`, raw binary). Pass `?auto=1` for auto-send stashing or `?share_target=1` for Share Sheet HTML confirmation. |
| `/clipboard` | `GET` | Read current desktop clipboard (or stashed pre-auto-send clipboard). Returns `image/png` with `X-Tene-Kind: image` or JSON (`kind: "text" \| "empty"`). |
| `/peers` | `GET` | Probe configured machines and return live online/offline status |
| `/healthz` | `GET` | Server health, version, build commit hash, machine name, and peer count |
| `/manifest.json`, `/sw.js` | `GET` | Dynamic Web App Manifest (`share_target`) and Service Worker |

---

## Development &amp; Testing

Run the full local suite (unit tests, hygiene scan, `ruff`, `node --check`, and `shellcheck`):

```bash
bash scripts/ci-local.sh
```
