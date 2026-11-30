from __future__ import annotations

import datetime as dt
import os
import pathlib
import platform
import shutil
import subprocess
import tempfile

from .config import Config

IS_MAC = platform.system() == "Darwin"


def _desktop_env() -> dict[str, str]:
    env = os.environ.copy()
    if IS_MAC:
        return env
    runtime_dir = env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
    env["XDG_RUNTIME_DIR"] = runtime_dir
    if not env.get("WAYLAND_DISPLAY"):
        for candidate in ("wayland-0", "wayland-1"):
            if os.path.exists(os.path.join(runtime_dir, candidate)):
                env["WAYLAND_DISPLAY"] = candidate
                break
    if not env.get("DBUS_SESSION_BUS_ADDRESS"):
        bus = os.path.join(runtime_dir, "bus")
        if os.path.exists(bus):
            env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path={bus}"
    return env


def copy_image_to_clipboard(png_path: pathlib.Path) -> None:
    if IS_MAC:
        escaped = str(png_path).replace("\\", "\\\\").replace('"', '\\"')
        script = f'set the clipboard to (read (POSIX file "{escaped}") as «class PNGf»)'
        subprocess.run(["/usr/bin/osascript", "-e", script], check=False, timeout=5)
        return
    env = _desktop_env()
    wl_copy = shutil.which("wl-copy")
    if wl_copy and env.get("WAYLAND_DISPLAY"):
        with png_path.open("rb") as f:
            subprocess.run(
                [wl_copy, "--type", "image/png"],
                stdin=f,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                start_new_session=True,
                check=False,
                timeout=5,
            )
        return
    xclip = shutil.which("xclip")
    if xclip:
        with png_path.open("rb") as f:
            subprocess.run(
                [xclip, "-selection", "clipboard", "-t", "image/png"],
                stdin=f,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                env=env,
                start_new_session=True,
                check=False,
                timeout=5,
            )


def copy_text_to_clipboard(text: str) -> None:
    data = text.encode("utf-8")
    if IS_MAC:
        subprocess.run(["/usr/bin/pbcopy"], input=data, check=False, timeout=5)
        return
    env = _desktop_env()
    wl_copy = shutil.which("wl-copy")
    cmd = (
        [wl_copy]
        if wl_copy and env.get("WAYLAND_DISPLAY")
        else ([shutil.which("xclip"), "-selection", "clipboard"] if shutil.which("xclip") else None)
    )
    if cmd and cmd[0]:
        subprocess.run(
            cmd,
            input=data,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
            check=False,
            timeout=5,
        )


def notify(title: str, body: str, icon_path: pathlib.Path | None = None) -> None:
    preview = body.strip().replace("\n", " ")[:120]
    if IS_MAC:
        safe_body = preview.replace("\\", "\\\\").replace('"', '\\"')
        safe_title = title.replace("\\", "\\\\").replace('"', '\\"')
        subprocess.Popen(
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
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=_desktop_env())


def ensure_png_bytes(raw: bytes) -> bytes:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return raw
    with tempfile.TemporaryDirectory(prefix="tene-") as tmp:
        in_path = pathlib.Path(tmp) / "input.img"
        out_path = pathlib.Path(tmp) / "output.png"
        in_path.write_bytes(raw)
        if IS_MAC:
            cmd = ["/usr/bin/sips", "-s", "format", "png", str(in_path), "--out", str(out_path)]
        else:
            magick = shutil.which("magick") or shutil.which("convert")
            ffmpeg = shutil.which("ffmpeg") or os.path.expanduser("~/.local/bin/ffmpeg")
            if magick:
                cmd = [magick, str(in_path), str(out_path)]
            elif os.path.exists(ffmpeg):
                cmd = [ffmpeg, "-y", "-i", str(in_path), str(out_path)]
            else:
                return raw
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=10)
        if out_path.exists() and out_path.stat().st_size > 0:
            return out_path.read_bytes()
    return raw


def looks_like_image(data: bytes, content_type: str = "", filename: str = "") -> bool:
    ct = content_type.lower()
    fn = filename.lower()
    if ct.startswith("image/") or fn.endswith(
        (".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".heif", ".bmp")
    ):
        return True
    if data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"BM")):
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


def save_image(config: Config, raw: bytes) -> pathlib.Path:
    config.drop_dir.mkdir(parents=True, exist_ok=True)
    png_bytes = ensure_png_bytes(raw)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
    dest = config.drop_dir / f"drop-{stamp}.png"
    latest = config.drop_dir / "latest.png"
    dest.write_bytes(png_bytes)
    latest.write_bytes(png_bytes)
    if config.enable_clipboard:
        copy_image_to_clipboard(latest)
    if config.enable_notifications:
        notify(
            f"Screenshot copied ({config.short_name})",
            f"Ready to paste (Ctrl+V / Cmd+V) • {dest.name}",
            latest,
        )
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
