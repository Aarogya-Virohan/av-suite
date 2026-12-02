"""
D-048: builds the CRM PWA icons from the existing AV mark (no new artwork).

    python3 frontend/crm/scripts/make-pwa-icons.py

Source: backend/app/services/posture/brand/av_mark.png (172 x 220, transparent).
Output (frontend/crm/public/pwa/): icon-192.png, icon-512.png (purpose "any"),
icon-maskable-512.png (purpose "maskable", mark inside the 80 % safe circle) and
apple-touch-icon.png (180 px, no transparency, iOS fills transparent pixels black).

The mark sits on white. Pass --bg "#RRGGBB" to put it on a brand colour instead.
"""
import argparse
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "backend/app/services/posture/brand/av_mark.png"
OUT = ROOT / "frontend/crm/public/pwa"


def icon(size: int, fill: float, bg: str) -> Image.Image:
    """Square icon: the mark's height is `fill` of the side, centred on `bg`."""
    mark = Image.open(SRC).convert("RGBA")
    height = round(size * fill)
    width = round(mark.width * height / mark.height)
    mark = mark.resize((width, height), Image.LANCZOS)
    canvas = Image.new("RGBA", (size, size), bg)
    canvas.alpha_composite(mark, ((size - width) // 2, (size - height) // 2))
    return canvas.convert("RGB")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bg", default="#FFFFFF")
    bg = parser.parse_args().bg
    OUT.mkdir(parents=True, exist_ok=True)
    icon(192, 0.70, bg).save(OUT / "icon-192.png", optimize=True)
    icon(512, 0.70, bg).save(OUT / "icon-512.png", optimize=True)
    # Maskable: launchers crop to a circle or rounded square. Everything that matters stays inside the central 80 %.
    icon(512, 0.52, bg).save(OUT / "icon-maskable-512.png", optimize=True)
    icon(180, 0.70, bg).save(OUT / "apple-touch-icon.png", optimize=True)


if __name__ == "__main__":
    main()
