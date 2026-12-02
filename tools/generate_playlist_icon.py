#!/usr/bin/env python3
"""Generate icons/logo_playlist.png - a 40x40 RGBA equalizer glyph.

Used as the playlist placeholder when no compiled station logo exists.
Pure standard library (no Pillow): the image is drawn as three accent bars
with 4x supersampling for smooth edges and encoded as PNG (RGBA).

Run from anywhere:
    python tools/generate_playlist_icon.py
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

SIZE = 40
SUPERSAMPLE = 4
W = SIZE * SUPERSAMPLE

# Accent color #F97316 (matches color_accent in lvgl_theme.yaml).
COLOR = (249, 115, 22)

# Equalizer bars in 40x40 coordinates: (x0, y0, x1, y1).
BARS = [
    (9, 18, 14, 30),
    (17, 12, 22, 30),
    (25, 21, 30, 30),
]


def build_mask() -> list[list[bool]]:
    mask = [[False] * W for _ in range(W)]
    for x0, y0, x1, y1 in BARS:
        for y in range(y0 * SUPERSAMPLE, y1 * SUPERSAMPLE):
            row = mask[y]
            for x in range(x0 * SUPERSAMPLE, x1 * SUPERSAMPLE):
                row[x] = True
    return mask


def encode_png() -> bytes:
    mask = build_mask()
    rows: list[bytes] = []
    for y in range(SIZE):
        row = bytearray([0])  # PNG filter: none
        for x in range(SIZE):
            hits = 0
            for dy in range(SUPERSAMPLE):
                src = mask[y * SUPERSAMPLE + dy]
                for dx in range(SUPERSAMPLE):
                    if src[x * SUPERSAMPLE + dx]:
                        hits += 1
            alpha = int(255 * hits / (SUPERSAMPLE * SUPERSAMPLE))
            row += bytes((COLOR[0], COLOR[1], COLOR[2], alpha))
        rows.append(bytes(row))
    raw = b"".join(rows)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def main() -> int:
    output = Path(__file__).resolve().parents[1] / "icons" / "logo_playlist.png"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(encode_png())
    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
