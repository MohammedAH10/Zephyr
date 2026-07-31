#!/usr/bin/env python3
"""Generate Zephyr app icons (pure stdlib: zlib/struct).

Design: a glowing orb on a transparent background - cyan/magenta
radial gradient with a bright core, matching the VUI cube's palette.
Outputs a 1024x1024 master (icons/icon.png) plus the sizes Tauri
expects. `npx tauri icon icons/icon.png` can regenerate the full
set later.
"""

import math
import struct
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "src-tauri" / "icons"
OUT.mkdir(parents=True, exist_ok=True)


def png_chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def write_png(path: Path, size: int, pixel_fn) -> None:
    rows = bytearray()
    for y in range(size):
        rows.append(0)  # filter: none
        for x in range(size):
            rows.extend(pixel_fn(x, y, size))
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # RGBA8
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(png_chunk(b"IHDR", ihdr))
        f.write(png_chunk(b"IDAT", zlib.compress(bytes(rows), 9)))
        f.write(png_chunk(b"IEND", b""))


def orb_pixel(x: int, y: int, size: int) -> tuple[int, int, int, int]:
    cx = cy = size / 2
    dx = (x - cx) / cx
    dy = (y - cy) / cy
    d = math.sqrt(dx * dx + dy * dy)

    if d >= 1.0:
        return (0, 0, 0, 0)

    # core glow falloff
    falloff = math.exp(-d * 3.2)
    # blue-ish body with warm center: cyan at edge -> indigo -> white core
    r = int(255 * falloff + 90 * (1 - falloff))
    g = int(240 * falloff + 70 * (1 - falloff))
    b = int(255 * falloff + 190 * (1 - falloff))
    a = int(255 * math.pow(1 - d * d, 1.6))
    return (r, g, b, a)


def ico_from_png(png_bytes: bytes) -> bytes:
    # single-entry 256x256 PNG-in-ICO
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png_bytes), 22)
    return header + entry + png_bytes


def main() -> None:
    write_png(OUT / "icon.png", 1024, orb_pixel)
    write_png(OUT / "32x32.png", 32, orb_pixel)
    write_png(OUT / "128x128.png", 128, orb_pixel)
    write_png(OUT / "128x128@2x.png", 256, orb_pixel)
    with open(OUT / "icon.ico", "wb") as f:
        f.write(ico_from_png((OUT / "128x128@2x.png").read_bytes()))
    print("icons written to", OUT)


if __name__ == "__main__":
    main()
