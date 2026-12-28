#!/usr/bin/env python3
"""Generate assets/icon.png and assets/icon.ico from the design in assets/icon.svg.

The SVG is the source of truth for the design (dark warm rounded square,
gold ring + dot, gold and cream bars). This script redraws the same shapes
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
BG = (30, 25, 19, 255)        # #1e1913
GOLD_HI = (227, 179, 85, 255)  # #e3b355
GOLD_LO = (168, 116, 28, 255)  # #a8741c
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
    d.rounded_rectangle([v(8), v(8), v(248), v(248)], radius=v(52), fill=BG)

    gold = _gold_gradient(s)
    mask = Image.new("L", (s, s), 0)
    m = ImageDraw.Draw(mask)
    # Border ring: outer rounded rect minus inner rounded rect
    m.rounded_rectangle([v(8), v(8), v(248), v(248)], radius=v(52), fill=255)
    m.rounded_rectangle([v(14), v(14), v(242), v(242)], radius=v(46), fill=0)
    # Ring (circle cx=128 cy=104 r=44, stroke 14)
    m.ellipse([v(128 - 51), v(104 - 51), v(128 + 51), v(104 + 51)], fill=255)
    m.ellipse([v(128 - 37), v(104 - 37), v(128 + 37), v(104 + 37)], fill=0)
    # Centre dot (r=13)
    m.ellipse([v(128 - 13), v(104 - 13), v(128 + 13), v(104 + 13)], fill=255)
    # Gold bar (M64 196h128, stroke 14, round caps)
    m.rounded_rectangle([v(64 - 7), v(196 - 7), v(192 + 7), v(196 + 7)],
                        radius=v(7), fill=255)
    img.paste(gold, (0, 0), mask)

    # Cream bar (M92 220h72, stroke 10, round caps)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([v(92 - 5), v(220 - 5), v(164 + 5), v(220 + 5)],
                        radius=v(5), fill=CREAM)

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
    print("Wrote assets/icon.png, assets/icon-256.png, assets/icon.ico, docs/icon.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
