#!/usr/bin/env python3
"""Draw the launcher's logo (assets/launcher_logo.png) and its two cartridges (assets/cartridge_*.png). Needs Pillow.

Our own drawing, so the pictures can be in the repository and in the downloads:
plain lettering, not the games' logo, and a plain grey cartridge with a flat
label, not a copy of the games' label art. The lettering is Aileron, the font
that comes with Pillow, which its maker gave to the public domain (CC0).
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


def logo(name: str) -> None:
    """The name of this program in two lines, with a line in the cartridges' colors between them."""
    width, height, fine = 1000, 400, 2
    image = Image.new("RGBA", (width * fine, height * fine), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)

    def line(text, y, size, gap, weight):
        """Centered, with gap between the letters; Aileron comes in one weight, so an outline in its own color makes it bolder."""
        font = ImageFont.load_default(size * fine)
        x = (width * fine - sum(font.getlength(c) + gap * fine for c in text) + gap * fine) / 2
        starts = []
        for c in text:
            starts.append((x, c))
            x += font.getlength(c) + gap * fine
        for color, extra in (("#0a1620", 7), ("#fff6dc", 0)):  # a dark edge, for bright backgrounds
            for x, c in starts:
                draw.text((x, y * fine), c, color, font, "ls", stroke_width=round((weight + extra) * fine), stroke_fill=color)

    line("Golden Sun", 196, 176, 4, 3.5)
    for x0, x1, color in ((80, 500, "#c8553d"), (500, 920, "#3d7ec8")):
        draw.rectangle([v * fine for v in (x0, 238, x1, 246)], fill=color)
    line("RECOMPILED", 352, 92, 22, 1.5)
    image = image.crop(image.getbbox())
    image.resize((round(image.width / fine), round(image.height / fine)), Image.LANCZOS).save(ASSETS / name, optimize=True)


logo("launcher_logo.png")
cartridge("cartridge_broken_seal.png", "#c8553d", "#7d2b2b", ["The", "Broken Seal"])
cartridge("cartridge_lost_age.png", "#3d7ec8", "#234a7d", ["The", "Lost Age"])
