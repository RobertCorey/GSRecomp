#!/usr/bin/env python3
"""Draw the launcher's two cartridges (assets/cartridge_*.png). Needs Pillow.

Our own drawing, so the pictures can be in the repository and in the downloads:
a plain grey cartridge with a flat label, not a copy of the games' label art.
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ASSETS = Path(__file__).resolve().parents[1] / "assets"
WIDTH, HEIGHT, FINE = 300, 340, 4  # drawn at FINE times the size, then reduced


def cartridge(name: str, top: str, bottom: str, words: list[str]) -> None:
    image = Image.new("RGBA", (WIDTH * FINE, HEIGHT * FINE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def box(x0, y0, x1, y1, radius, fill):
        draw.rounded_rectangle([v * FINE for v in (x0, y0, x1, y1)], radius * FINE, fill)

    box(10, 10, 290, 330, 18, "#3a3b42")
    box(14, 14, 286, 326, 15, "#62646d")
    for y in (26, 36, 46):
        box(70, y, 230, y + 4, 2, "#4b4d55")
    box(38, 72, 262, 292, 12, "#2f3036")
    # The label: two bands of color with a line of hills between them.
    label = Image.new("RGBA", image.size, (0, 0, 0, 0))
    paint = ImageDraw.Draw(label)
    paint.rectangle([v * FINE for v in (42, 76, 258, 288)], fill=top)
    paint.polygon([(x * FINE, y * FINE) for x, y in
                   ((42, 214), (92, 176), (128, 204), (176, 158), (222, 200), (258, 180), (258, 288), (42, 288))],
                  fill=bottom)
    mask = Image.new("L", image.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([v * FINE for v in (42, 76, 258, 288)], 9 * FINE, 255)
    image.paste(label, (0, 0), mask)
    font = ImageFont.load_default(30 * FINE)
    for line, word in enumerate(words):
        draw.text((150 * FINE, (106 + 34 * line) * FINE), word, "#fff6dc", font, "mm",
                  stroke_width=2 * FINE, stroke_fill="#2a1d1a")
    draw.polygon([(x * FINE, y * FINE) for x, y in ((136, 304), (164, 304), (150, 318))], fill="#4b4d55")
    image.resize((WIDTH, HEIGHT), Image.LANCZOS).save(ASSETS / name, optimize=True)


cartridge("cartridge_broken_seal.png", "#c8553d", "#7d2b2b", ["The", "Broken Seal"])
cartridge("cartridge_lost_age.png", "#3d7ec8", "#234a7d", ["The", "Lost Age"])
