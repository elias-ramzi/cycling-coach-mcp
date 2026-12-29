#!/usr/bin/env python3
"""Generate Cuisine for Mac's icon: the app's accent green with the Sport
tab's pulse line, drawn pixel by pixel so the repo stays stdlib-only.

    python3 scripts/make_icon.py            # writes Cuisine.icns next to the sources

The PNG is written by hand (zlib + struct are stdlib), then declined into an
.iconset with sips and packed with iconutil — both macOS tools, no dependency.
macOS applies its own rounded-rect mask to app icons, so the artwork is a
full-bleed square; the pulse is drawn inside the safe area the mask leaves.
"""

from __future__ import annotations

import struct
import subprocess
import sys
import zlib
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
SOURCES_DIR = SCRIPTS_DIR.parent / "CuisineLauncher"
SIZE = 1024

# The web app's accent (app.css --color-accent) and its Sport tab icon: a
# pulse line on a 24-unit grid, scaled up here.
GREEN = (0x1F, 0x6B, 0x4A)
WHITE = (0xFF, 0xFF, 0xFF)
# The pulse polyline from index.html's #i-sport symbol, in 24-unit coordinates.
PULSE = [(3, 12), (7, 12), (9.5, 5), (14.5, 19), (17, 12), (21, 12)]


def blend(
    dst: tuple[int, int, int], src: tuple[int, int, int], alpha: float
) -> tuple[int, int, int]:
    # strict=True: both tuples are RGB triples by construction; a length
    # mismatch here is a bug to hear about, not a truncation to allow.
    return tuple(round(d * (1 - alpha) + s * alpha) for d, s in zip(dst, src, strict=True))  # type: ignore[return-value]


def render() -> bytes:
    """The icon as raw RGB rows, antialiased by supersampling 2x."""
    scale = 2
    n = SIZE * scale
    pixels = bytearray(n * n * 3)
    for i in range(0, len(pixels), 3):
        pixels[i : i + 3] = bytes(GREEN)

    # The pulse, mapped from the 24-unit grid into the icon's safe area: the
    # grid fills the middle 60% so the rounded mask never clips a peak.
    margin = n * 0.2
    span = n - 2 * margin

    def to_px(point: tuple[float, float]) -> tuple[float, float]:
        return (margin + point[0] / 24 * span, margin + point[1] / 24 * span)

    # Stroke half-width: a 24-grid stroke of 1.6 units reads well at small sizes.
    half = 1.6 / 24 * span / 2

    def segment_distance(
        px: float, py: float, a: tuple[float, float], b: tuple[float, float]
    ) -> float:
        ax, ay = a
        bx, by = b
        dx, dy = bx - ax, by - ay
        length_sq = dx * dx + dy * dy
        t = (
            0.0
            if length_sq == 0
            else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length_sq))
        )
        cx, cy = ax + t * dx, ay + t * dy
        return ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5

    points = [to_px(p) for p in PULSE]
    min_x = int(min(p[0] for p in points) - half - 2)
    max_x = int(max(p[0] for p in points) + half + 2)
    min_y = int(min(p[1] for p in points) - half - 2)
    max_y = int(max(p[1] for p in points) + half + 2)
    for y in range(max(0, min_y), min(n, max_y + 1)):
        for x in range(max(0, min_x), min(n, max_x + 1)):
            distance = min(
                segment_distance(x + 0.5, y + 0.5, points[i], points[i + 1])
                for i in range(len(points) - 1)
            )
            # One pixel of antialiasing at the stroke edge.
            alpha = max(0.0, min(1.0, half + 0.5 - distance))
            if alpha <= 0:
                continue
            # Round caps and joins: also measure distance to the vertices.
            for vertex in points:
                alpha = max(
                    alpha,
                    max(
                        0.0,
                        min(1.0, half + 0.5 - ((x - vertex[0]) ** 2 + (y - vertex[1]) ** 2) ** 0.5),
                    ),
                )
            offset = (y * n + x) * 3
            current = (pixels[offset], pixels[offset + 1], pixels[offset + 2])
            pixels[offset : offset + 3] = bytes(blend(current, WHITE, alpha))

    # Downsample 2x -> 1x (box filter) for the final antialiasing.
    out = bytearray(SIZE * SIZE * 3)
    for y in range(SIZE):
        for x in range(SIZE):
            totals = [0, 0, 0]
            for dy in range(scale):
                for dx in range(scale):
                    offset = ((y * scale + dy) * n + (x * scale + dx)) * 3
                    for c in range(3):
                        totals[c] += pixels[offset + c]
            offset = (y * SIZE + x) * 3
            count = scale * scale
            out[offset : offset + 3] = bytes(t // count for t in totals)
    return bytes(out)


def write_png(path: Path, rgb: bytes, size: int) -> None:
    """A PNG from raw RGB rows: filter 0 per scanline, zlib, three chunks."""

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    scanlines = b"".join(b"\x00" + rgb[y * size * 3 : (y + 1) * size * 3] for y in range(size))
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(scanlines, 9))
        + chunk(b"IEND", b"")
    )


def main() -> int:
    # Both the master PNG and the iconset are intermediates: they live in
    # build/ (gitignored). Only the packed Cuisine.icns sits with the sources.
    build_dir = SCRIPTS_DIR.parent / "build"
    build_dir.mkdir(exist_ok=True)
    iconset = build_dir / "Cuisine.iconset"
    iconset.mkdir(exist_ok=True)
    png = build_dir / "Cuisine-master.png"
    print("drawing the pulse…", flush=True)
    write_png(png, render(), SIZE)

    # Every size an .icns wants, as (filename, pixels) — explicit, because the
    # retina suffix vs pixel count mapping is easy to get wrong twice.
    variants = [
        ("icon_16x16.png", 16),
        ("icon_16x16@2x.png", 32),
        ("icon_32x32.png", 32),
        ("icon_32x32@2x.png", 64),
        ("icon_128x128.png", 128),
        ("icon_128x128@2x.png", 256),
        ("icon_256x256.png", 256),
        ("icon_256x256@2x.png", 512),
        ("icon_512x512.png", 512),
        ("icon_512x512@2x.png", 1024),
    ]
    for name, pixels in variants:
        subprocess.run(
            ["sips", "-z", str(pixels), str(pixels), str(png), "--out", str(iconset / name)],
            check=True,
            capture_output=True,
        )
    target = SOURCES_DIR / "Cuisine.icns"
    subprocess.run(
        ["iconutil", "-c", "icns", str(iconset), "-o", str(target)], check=True, capture_output=True
    )
    print(f"wrote {target}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
