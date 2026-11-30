from __future__ import annotations

import datetime as dt
import pathlib

from .clipboard import copy_image_to_clipboard, copy_text_to_clipboard, ensure_png_bytes, notify
from .config import Config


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
    if (
        len(data) >= 12
        and data[4:8] == b"ftyp"
        and data[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"avif")
    ):
        return True
    return False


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
