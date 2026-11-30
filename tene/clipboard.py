from __future__ import annotations

import datetime as dt
import os
import pathlib
import platform
import re
import shutil
import subprocess
import tempfile

from .config import Config

SYSTEM = platform.system()
IS_MAC = SYSTEM == "Darwin"
IS_WIN = SYSTEM == "Windows"
WIN_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _desktop_env() -> dict[str, str]:
    env = os.environ.copy()
    if IS_MAC:
        env.setdefault("LC_CTYPE", "UTF-8")
        env.setdefault("LANG", "en_US.UTF-8")
        return env
    if IS_WIN:
        return env
    uid = os.getuid() if hasattr(os, "getuid") else 1000
    runtime_dir = env.get("XDG_RUNTIME_DIR") or f"/run/user/{uid}"
    env["XDG_RUNTIME_DIR"] = runtime_dir
    if not env.get("WAYLAND_DISPLAY"):
        for candidate in ("wayland-0", "wayland-1"):
            if os.path.exists(os.path.join(runtime_dir, candidate)):
                env["WAYLAND_DISPLAY"] = candidate
                break
    if not env.get("DISPLAY"):
        for num in ("0", "1"):
            if os.path.exists(f"/tmp/.X11-unix/X{num}"):
                env["DISPLAY"] = f":{num}"
                break
    if not env.get("DBUS_SESSION_BUS_ADDRESS"):
        bus = os.path.join(runtime_dir, "bus")
        if os.path.exists(bus):
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    return env


def _win_powershell() -> str:
    return shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh") or "powershell.exe"


def _run_safe(cmd: list[str], **kwargs: object) -> None:
    try:
        subprocess.run(cmd, check=False, **kwargs)
    except (OSError, subprocess.TimeoutExpired):
        pass


def _popen_safe(cmd: list[str], **kwargs: object) -> None:
    try:
        subprocess.Popen(cmd, **kwargs)
    except OSError:
        pass


def _run_ps(
    script: str,
    *,
    input_bytes: bytes | None = None,
    extra_env: dict[str, str] | None = None,
    wait: bool = True,
) -> None:
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    cmd = [_win_powershell(), "-NoProfile", "-NonInteractive", "-STA", "-Command", script]
    kwargs: dict[str, object] = {
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
        "env": env,
    }
    if WIN_NO_WINDOW:
        kwargs["creationflags"] = WIN_NO_WINDOW
    if wait:
        _run_safe(cmd, input=input_bytes, timeout=20, **kwargs)
    else:
        _popen_safe(cmd, **kwargs)


def copy_image_to_clipboard(img_path: pathlib.Path, *, is_png: bool = True) -> None:
    if IS_WIN:
        script = (
            "Add-Type -AssemblyName System.Windows.Forms, System.Drawing; "
            "$img = [System.Drawing.Image]::FromFile($env:TENE_CLIP_PATH); "
            "try { [System.Windows.Forms.Clipboard]::SetImage($img) } finally { $img.Dispose() }"
        )
        _run_ps(script, extra_env={"TENE_CLIP_PATH": str(img_path)})
        return
    if not is_png:
        return
    if IS_MAC:
        escaped = str(img_path).replace("\\", "\\\\").replace('"', '\\"')
        script = f'set the clipboard to (read (POSIX file "{escaped}") as «class PNGf»)'
        _run_safe(["/usr/bin/osascript", "-e", script], timeout=8)
        return
    env = _desktop_env()
    wl_copy = shutil.which("wl-copy")
    if wl_copy and env.get("WAYLAND_DISPLAY"):
        with img_path.open("rb") as f:
            _run_safe(
                [wl_copy, "--type", "image/png"],
                stdin=f,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                start_new_session=True,
                timeout=8,
            )
        return
    xclip = shutil.which("xclip")
    if xclip and env.get("DISPLAY"):
        with img_path.open("rb") as f:
            _run_safe(
                [xclip, "-selection", "clipboard", "-t", "image/png"],
                stdin=f,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                start_new_session=True,
                timeout=8,
            )


def copy_text_to_clipboard(text: str) -> None:
    data = text.encode("utf-8")
    if IS_WIN:
        script = (
            "Add-Type -AssemblyName System.Windows.Forms; "
            "[Console]::InputEncoding = [System.Text.Encoding]::UTF8; "
            "$t = [Console]::In.ReadToEnd(); "
            "if ($t.Length -gt 0) { [System.Windows.Forms.Clipboard]::SetText($t) }"
        )
        _run_ps(script, input_bytes=data)
        return
    env = _desktop_env()
    if IS_MAC:
        _run_safe(["/usr/bin/pbcopy"], input=data, env=env, timeout=8)
        return
    wl_copy = shutil.which("wl-copy")
    if wl_copy and env.get("WAYLAND_DISPLAY"):
        cmd = [wl_copy]
    elif shutil.which("xclip") and env.get("DISPLAY"):
        cmd = [shutil.which("xclip") or "xclip", "-selection", "clipboard"]
    else:
        return
    _run_safe(
        cmd,
        input=data,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=True,
        timeout=8,
    )


def _run_capture(cmd: list[str], **kwargs: object) -> tuple[int, bytes]:
    try:
        res = subprocess.run(cmd, check=False, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **kwargs)
        return res.returncode, res.stdout or b""
    except (OSError, subprocess.TimeoutExpired):
        return 1, b""


def _read_clipboard_windows() -> tuple[str, bytes | str]:
    with tempfile.TemporaryDirectory(prefix="tene-pull-") as tmp:
        out_img = pathlib.Path(tmp) / "clip.png"
        script = (
            "Add-Type -AssemblyName System.Windows.Forms, System.Drawing; "
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "if ([System.Windows.Forms.Clipboard]::ContainsImage()) { "
            "$img = [System.Windows.Forms.Clipboard]::GetImage(); "
            "try { $img.Save($env:TENE_PULL_IMG, [System.Drawing.Imaging.ImageFormat]::Png) } finally { $img.Dispose() }; "
            "Write-Output '__TENE_IMG__' "
            "} elseif ([System.Windows.Forms.Clipboard]::ContainsText()) { "
            "[Console]::Out.Write([System.Windows.Forms.Clipboard]::GetText()) }"
        )
        env = os.environ.copy()
        env["TENE_PULL_IMG"] = str(out_img)
        cmd = [_win_powershell(), "-NoProfile", "-NonInteractive", "-STA", "-Command", script]
        kwargs: dict[str, object] = {"env": env, "timeout": 20}
        if WIN_NO_WINDOW:
            kwargs["creationflags"] = WIN_NO_WINDOW
        rc, stdout = _run_capture(cmd, **kwargs)
        if rc == 0 and out_img.exists() and out_img.stat().st_size > 0:
            raw = out_img.read_bytes()
            if raw.startswith(PNG_MAGIC):
                return "image", raw
        if rc == 0:
            text = stdout.decode("utf-8", errors="replace")
            if text.strip() and text.strip() != "__TENE_IMG__":
                return "text", text
    return "empty", ""


def _read_clipboard_mac() -> tuple[str, bytes | str]:
    env = _desktop_env()
    rc_info, info_out = _run_capture(["/usr/bin/osascript", "-e", "clipboard info"], env=env, timeout=6)
    info_text = info_out.decode("utf-8", errors="replace") if rc_info == 0 else ""
    if "PNGf" in info_text or "TIFF" in info_text:
        with tempfile.TemporaryDirectory(prefix="tene-pull-") as tmp:
            out_img = pathlib.Path(tmp) / "clip.png"
            escaped = str(out_img).replace("\\", "\\\\").replace('"', '\\"')
            script = (
                f'set f to open for access (POSIX file "{escaped}") with write permission\n'
                "try\n"
                "set eof of f to 0\n"
                "write (the clipboard as «class PNGf») to f\n"
                "end try\n"
                "close access f"
            )
            _run_safe(["/usr/bin/osascript", "-e", script], env=env, timeout=8)
            if out_img.exists() and out_img.stat().st_size > 0:
                raw = out_img.read_bytes()
                if raw.startswith(PNG_MAGIC):
                    return "image", raw
    rc_txt, txt_out = _run_capture(["/usr/bin/pbpaste"], env=env, timeout=6)
    if rc_txt == 0 and txt_out:
        text = txt_out.decode("utf-8", errors="replace")
        if text.strip():
            return "text", text
    return "empty", ""


def _read_clipboard_linux() -> tuple[str, bytes | str]:
    env = _desktop_env()
    wl_paste = shutil.which("wl-paste")
    if wl_paste and env.get("WAYLAND_DISPLAY"):
        rc_t, types_out = _run_capture([wl_paste, "--list-types"], env=env, timeout=4)
        types = {line.strip().lower() for line in types_out.decode("utf-8", errors="replace").splitlines() if line.strip()} if rc_t == 0 else set()
        img_type = "image/png" if "image/png" in types else next((t for t in types if t.startswith("image/")), "")
        if img_type:
            rc_i, raw = _run_capture([wl_paste, "--no-newline", "--type", img_type], env=env, timeout=8)
            if rc_i == 0 and raw:
                png_bytes, ok = ensure_png_bytes(raw)
                if ok:
                    return "image", png_bytes
        rc_txt, txt_out = _run_capture([wl_paste, "--no-newline"], env=env, timeout=4)
        if rc_txt == 0 and txt_out:
            text = txt_out.decode("utf-8", errors="replace")
            if text.strip():
                return "text", text
        return "empty", ""
    xclip = shutil.which("xclip")
    if xclip and env.get("DISPLAY"):
        rc_t, types_out = _run_capture([xclip, "-selection", "clipboard", "-o", "-t", "TARGETS"], env=env, timeout=4)
        types = {line.strip().lower() for line in types_out.decode("utf-8", errors="replace").splitlines() if line.strip()} if rc_t == 0 else set()
        if "image/png" in types:
            rc_i, raw = _run_capture([xclip, "-selection", "clipboard", "-o", "-t", "image/png"], env=env, timeout=8)
            if rc_i == 0 and raw.startswith(PNG_MAGIC):
                return "image", raw
        rc_txt, txt_out = _run_capture([xclip, "-selection", "clipboard", "-o", "-t", "UTF8_STRING"], env=env, timeout=4)
        if rc_txt != 0 or not txt_out:
            rc_txt, txt_out = _run_capture([xclip, "-selection", "clipboard", "-o"], env=env, timeout=4)
        if rc_txt == 0 and txt_out:
            text = txt_out.decode("utf-8", errors="replace")
            if text.strip():
                return "text", text
    return "empty", ""


def read_clipboard(config: Config) -> tuple[str, bytes | str]:
    if not config.enable_clipboard:
        latest_txt = config.drop_dir / "latest.txt"
        if latest_txt.exists():
            text = latest_txt.read_text(encoding="utf-8", errors="replace")
            if text.strip():
                return "text", text
        latest_png = config.drop_dir / "latest.png"
        if latest_png.exists():
            raw = latest_png.read_bytes()
            if raw.startswith(PNG_MAGIC):
                return "image", raw
        return "empty", ""
    if IS_WIN:
        return _read_clipboard_windows()
    if IS_MAC:
        return _read_clipboard_mac()
    return _read_clipboard_linux()


def notify(title: str, body: str, icon_path: pathlib.Path | None = None) -> None:
    preview = body.strip().replace("\n", " ")[:120]
    if IS_WIN:
        script = (
            "Add-Type -AssemblyName System.Windows.Forms, System.Drawing; "
            "$n = New-Object System.Windows.Forms.NotifyIcon; "
            "$n.Icon = [System.Drawing.SystemIcons]::Information; "
            "$n.BalloonTipTitle = $env:TENE_TITLE; "
            "$n.BalloonTipText = $env:TENE_BODY; "
            "$n.Visible = $true; $n.ShowBalloonTip(3000); "
            "Start-Sleep -Milliseconds 3200; $n.Dispose()"
        )
        _run_ps(script, extra_env={"TENE_TITLE": title, "TENE_BODY": preview}, wait=False)
        return
    if IS_MAC:
        safe_body = preview.replace("\\", "\\\\").replace('"', '\\"')
        safe_title = title.replace("\\", "\\\\").replace('"', '\\"')
        _popen_safe(
            ["/usr/bin/osascript", "-e", f'display notification "{safe_body}" with title "{safe_title}"'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return
    notify_send = shutil.which("notify-send")
    if not notify_send:
        return
    cmd = [notify_send, "-a", "Tene", "-t", "3500"]
    if icon_path and icon_path.exists():
        cmd.extend(["-i", str(icon_path)])
    cmd.extend([title, preview])
    _popen_safe(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_desktop_env())


def _detect_image_ext(data: bytes, filename: str = "") -> str:
    if data.startswith(PNG_MAGIC):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ".gif"
    if data.startswith(b"BM"):
        return ".bmp"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1"):
        return ".heic"
    if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] == b"avif":
        return ".avif"
    ext = pathlib.Path(filename).suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".heif", ".bmp"):
        return ext
    return ".bin"


def ensure_png_bytes(raw: bytes) -> tuple[bytes, bool]:
    if raw.startswith(PNG_MAGIC):
        return raw, True
    with tempfile.TemporaryDirectory(prefix="tene-") as tmp:
        in_path = pathlib.Path(tmp) / "input.img"
        out_path = pathlib.Path(tmp) / "output.png"
        in_path.write_bytes(raw)
        if IS_WIN:
            script = (
                "Add-Type -AssemblyName System.Drawing; "
                "$img = [System.Drawing.Image]::FromFile($env:TENE_IN_PATH); "
                "try { $img.Save($env:TENE_OUT_PATH, [System.Drawing.Imaging.ImageFormat]::Png) } "
                "finally { $img.Dispose() }"
            )
            _run_ps(script, extra_env={"TENE_IN_PATH": str(in_path), "TENE_OUT_PATH": str(out_path)})
        elif IS_MAC:
            _run_safe(
                ["/usr/bin/sips", "-s", "format", "png", str(in_path), "--out", str(out_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=12,
            )
        else:
            magick = shutil.which("magick") or shutil.which("convert")
            ffmpeg = shutil.which("ffmpeg") or os.path.expanduser("~/.local/bin/ffmpeg")
            if magick:
                _run_safe(
                    [magick, str(in_path), str(out_path)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=12,
                )
            elif os.path.exists(ffmpeg):
                _run_safe(
                    [ffmpeg, "-y", "-i", str(in_path), str(out_path)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=12,
                )
        if out_path.exists() and out_path.stat().st_size > 0:
            converted = out_path.read_bytes()
            if converted.startswith(PNG_MAGIC):
                return converted, True
    return raw, False


def looks_like_image(data: bytes, content_type: str = "", filename: str = "") -> bool:
    ct = content_type.lower()
    fn = filename.lower()
    if ct.startswith("image/") or fn.endswith(
        (".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".heif", ".bmp")
    ):
        return True
    if data.startswith((PNG_MAGIC, b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"BM")):
        return True
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return (
        len(data) >= 12
        and data[4:8] == b"ftyp"
        and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"avif")
    )


def append_log(log_file: pathlib.Path, message: str) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().isoformat(timespec="seconds")
    with log_file.open("a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {message}\n")


def save_image(config: Config, raw: bytes, filename: str = "") -> pathlib.Path:
    config.drop_dir.mkdir(parents=True, exist_ok=True)
    img_bytes, is_png = ensure_png_bytes(raw)
    ext = ".png" if is_png else _detect_image_ext(img_bytes, filename)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    dest = config.drop_dir / f"drop-{stamp}{ext}"
    dest.write_bytes(img_bytes)
    latest = config.drop_dir / f"latest{ext}"
    latest.write_bytes(img_bytes)
    if config.enable_clipboard:
        copy_image_to_clipboard(latest, is_png=is_png)
    if config.enable_notifications:
        msg = f"Ready to paste (Ctrl+V / Cmd+V) • {dest.name}" if is_png else f"Saved • {dest.name}"
        notify(f"Screenshot copied ({config.short_name})" if is_png else f"Image saved ({config.short_name})", msg, latest if is_png else None)
    return dest


def save_file(config: Config, raw: bytes, filename: str = "upload.bin") -> pathlib.Path:
    config.drop_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", pathlib.Path(filename).name).strip("._") or "upload.bin"
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    dest = config.drop_dir / f"drop-{stamp}-{safe}"
    dest.write_bytes(raw)
    if config.enable_notifications:
        notify(f"File saved ({config.short_name})", dest.name)
    return dest


def save_text(config: Config, text: str) -> pathlib.Path:
    config.drop_dir.mkdir(parents=True, exist_ok=True)
    latest = config.drop_dir / "latest.txt"
    latest.write_text(text, encoding="utf-8")
    append_log(config.history_file, text)
    if config.enable_clipboard:
        copy_text_to_clipboard(text)
    if config.enable_notifications:
        notify(f"Text copied ({config.short_name})", text)
    return latest
