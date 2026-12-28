#!/usr/bin/env python3
"""Generate assets/icon.png and assets/icon.ico from the design in assets/icon.svg.

The SVG is the source of truth for the design (dark warm rounded square,
gold orbit ring with nodes and a gold mouse cursor). This script redraws the same shapes
with Pillow at 4x supersampling so the PNG/ICO match the SVG without needing
an SVG rasterizer on the build machine. If you change icon.svg, update the
coordinates/colors here to match, then re-run:

    python scripts/make_icons.py

Outputs:
    assets/icon.png      512x512 (docs site, Linux hicolor, macOS iconset)
    assets/icon-256.png  256x256
    assets/icon.ico      multi-size Windows icon (16..256)
    docs/icon.png        copy for the GitHub Pages site in docs/
"""
from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SS = 4  # supersampling factor
SIZE = 256

# Colors from assets/icon.svg
BG = (26, 20, 14, 255)        # between #241b12 and #14100c
GOLD_HI = (240, 198, 109, 255)  # #f0c66d
GOLD_LO = (181, 127, 34, 255)  # #b57f22
CREAM = (242, 232, 216, 255)   # #f2e8d8


def _lerp(a: tuple, b: tuple, t: float) -> tuple:
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(4))


def _gold_gradient(size: int) -> Image.Image:
    """Diagonal gold gradient matching the SVG linearGradient (0,0)->(1,1)."""
    grad = Image.new("RGBA", (size, size))
    px = grad.load()
    for y in range(size):
        for x in range(size):
            px[x, y] = _lerp(GOLD_HI, GOLD_LO, (x + y) / (2 * (size - 1)))
    return grad


def render(size: int = SIZE) -> Image.Image:
    """Draw the icon at `size` px (supersampled, then downscaled)."""
    s = size * SS
    k = s / 256.0  # SVG viewBox units -> pixels

    def v(n: float) -> float:
        return n * k

    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Rounded square background + gold border (SVG rect 8,8 240x240 rx=52)
    d.rounded_rectangle([v(8), v(8), v(248), v(248)], radius=v(54), fill=BG)

    gold = _gold_gradient(s)
    mask = Image.new("L", (s, s), 0)
    m = ImageDraw.Draw(mask)
    # Border ring: outer rounded rect minus inner rounded rect
    m.rounded_rectangle([v(8), v(8), v(248), v(248)], radius=v(54), fill=255)
    m.rounded_rectangle([v(14), v(14), v(242), v(242)], radius=v(48), fill=0)
    # Orbit ring (centre 128,128 r=82, stroke 13), open at the top right:
    # arc from 315deg going the long way round to 345deg in Pillow angles.
    m.arc([v(128 - 82), v(128 - 82), v(128 + 82), v(128 + 82)],
          start=345, end=315, fill=255, width=round(v(13)))
    # Orbit node, lower left (cx=60 cy=196 r=8)
    m.ellipse([v(60 - 8), v(196 - 8), v(60 + 8), v(196 + 8)], fill=255)
    # Mouse cursor polygon
    cursor = [(104, 70), (104, 178), (133, 149), (149, 190),
              (170, 182), (154, 141), (190, 141)]
    m.polygon([(v(x), v(y)) for x, y in cursor], fill=255)
    img.paste(gold, (0, 0), mask)

    d = ImageDraw.Draw(img)
    # Cursor outline (dark stroke, round joins approximated by joint="curve")
    d.line([(v(x), v(y)) for x, y in cursor + [cursor[0]]],
           fill=(20, 16, 12, 255), width=round(v(7)), joint="curve")
    # Cream orbit node, top right (cx=196 cy=72 r=11)
    d.ellipse([v(196 - 11), v(72 - 11), v(196 + 11), v(72 + 11)], fill=CREAM)

    return img.resize((size, size), Image.LANCZOS)


def main() -> int:
    assets = ROOT / "assets"
    icon512 = render(512)
    icon512.save(assets / "icon.png")
    icon256 = icon512.resize((256, 256), Image.LANCZOS)
    icon256.save(assets / "icon-256.png")
    icon256.save(
        assets / "icon.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
               (128, 128), (256, 256)],
    )
    docs = ROOT / "docs"
    docs.mkdir(exist_ok=True)
    shutil.copyfile(assets / "icon-256.png", docs / "icon.png")
    shutil.copyfile(assets / "icon.svg", docs / "icon.svg")
    print("Wrote assets/icon.png, assets/icon-256.png, assets/icon.ico, docs/icon.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
