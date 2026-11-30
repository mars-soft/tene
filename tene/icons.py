from __future__ import annotations

import functools
import math
import struct
import zlib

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
    vx = bx - ax
    vy = by - ay
    wx = px - ax
    wy = py - ay
    denom = vx * vx + vy * vy
    t = 0.0 if denom == 0.0 else max(0.0, min(1.0, (wx * vx + wy * vy) / denom))
    dx = px - (ax + t * vx)
    dy = py - (ay + t * vy)
    return math.hypot(dx, dy)


def _sd_round_rect(px: float, py: float, half: float, radius: float) -> float:
    qx = abs(px - 256.0) - (half - radius)
    qy = abs(py - 256.0) - (half - radius)
    ox = max(qx, 0.0)
    oy = max(qy, 0.0)
    return math.hypot(ox, oy) + min(max(qx, qy), 0.0) - radius


@functools.lru_cache(maxsize=8)
def render_icon_png(size: int, maskable: bool = False) -> bytes:
    bg = (15, 23, 42, 255)
    ring = (29, 82, 113, 255)
    cyan = (56, 189, 248, 255)
    light = (226, 232, 240, 255)
    clear = (0, 0, 0, 0)

    scale = 512.0 / float(size)
    rows = bytearray()
    for y in range(size):
        rows.append(0)
        v = (y + 0.5) * scale
        for x in range(size):
            u = (x + 0.5) * scale
            if not maskable and _sd_round_rect(u, v, 256.0, 112.0) > 0.0:
                rows.extend(clear)
                continue
            color = bg
            if not maskable:
                ring_d = abs(_sd_round_rect(u, v, 220.0, 88.0))
                if ring_d <= 8.0:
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
