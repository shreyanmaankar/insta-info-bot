"""Profile picture designs (saffron #FF9933 + black + white only).

Run:  .venv\\Scripts\\python -m bot.brand            -> renders all options + a preview sheet
      .venv\\Scripts\\python -m bot.brand choose B   -> saves option B as assets/profile.png
"""
from __future__ import annotations

import math
import shutil
import sys

from PIL import Image, ImageDraw

from bot.config import ASSETS_DIR, CFG
from bot.render import BLACK, SAFFRON, WHITE, font

S = 1080                     # Instagram profile pictures: square, shown as a circle
OUT = ASSETS_DIR / "profile_options"
C = S // 2


def _canvas(bg):
    img = Image.new("RGB", (S, S), bg)
    return img, ImageDraw.Draw(img)


def _centered(d, text, f, y, fill):
    d.text((C, y), text, font=f, fill=fill, anchor="mm")


def option_a():
    """'i' info mark: saffron field, white bold i, black dot."""
    img, d = _canvas(SAFFRON)
    f = font("bodybold", 760)
    # draw the i stem without its dot by masking the top
    d.text((C, C + 120), "ı", font=f, fill=WHITE, anchor="mm")          # dotless i
    d.ellipse((C - 95, 175, C + 95, 365), fill=BLACK)                     # the dot = black circle
    return img


def option_b():
    """Globe + info: black field, saffron globe lines, white 'i' in the middle."""
    img, d = _canvas(BLACK)
    r = 400
    lw = 26
    d.ellipse((C - r, C - r, C + r, C + r), outline=SAFFRON, width=lw)
    for k in (0.45, 0.85):                                                 # meridians
        rx = int(r * k)
        d.ellipse((C - rx, C - r, C + rx, C + r), outline=SAFFRON, width=lw - 8)
    for lat in (-0.5, 0.5):                                                # latitudes
        y = C + int(r * lat)
        half = int(r * math.sqrt(1 - lat * lat)) - lw
        d.line((C - half, y, C + half, y), fill=SAFFRON, width=lw - 8)
    d.line((C - r + lw, C, C + r - lw, C), fill=SAFFRON, width=lw - 8)
    # white disc with black i in the centre
    d.ellipse((C - 190, C - 190, C + 190, C + 190), fill=WHITE)
    f = font("bodybold", 330)
    d.text((C, C + 40), "ı", font=f, fill=BLACK, anchor="mm")
    d.ellipse((C - 40, C - 150, C + 40, C - 70), fill=SAFFRON)
    return img


def option_c():
    """Stacked wordmark: ALL / INFO / FOR ALL on black, INFO in saffron."""
    img, d = _canvas(BLACK)
    d.ellipse((60, 60, S - 60, S - 60), outline=SAFFRON, width=18)
    _centered(d, "ALL", font("head", 230), C - 215, WHITE)
    _centered(d, "INFO", font("head", 400), C + 10, SAFFRON)
    _centered(d, "FOR ALL", font("head", 200), C + 245, WHITE)
    return img


def option_d():
    """A4A monogram ('All 4 All'): saffron field, black A + white 4 + black A."""
    img, d = _canvas(SAFFRON)
    f = font("anton", 470)
    parts = [("A", BLACK), ("4", WHITE), ("A", BLACK)]
    widths = [f.getlength(p) for p, _ in parts]
    gap = 10
    x = C - (sum(widths) + gap * 2) / 2
    for (p, col), w in zip(parts, widths):
        d.text((x, C + 10), p, font=f, fill=col, anchor="lm")
        x += w + gap
    _centered(d, "ALL INFO FOR ALL", font("anton", 74), C + 330, BLACK)
    return img


OPTIONS = {"A": ("Info 'i'", option_a), "B": ("Globe + info", option_b),
           "C": ("Stacked wordmark", option_c), "D": ("A4A monogram", option_d)}


def circle(img: Image.Image, size: int) -> Image.Image:
    """How Instagram shows it: a circle (on a white background)."""
    small = img.resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    out = Image.new("RGB", (size, size), (255, 255, 255))
    out.paste(small, (0, 0), mask.resize((size, size), Image.LANCZOS))
    return out


def preview_sheet(images: dict) -> Image.Image:
    cell = 420
    sheet = Image.new("RGB", (cell * len(images), cell + 230), (250, 250, 250))
    d = ImageDraw.Draw(sheet)
    for i, (key, img) in enumerate(images.items()):
        x = i * cell
        sheet.paste(circle(img, 360), (x + 30, 20))
        sheet.paste(circle(img, 110), (x + 60, cell + 10))     # real profile size
        sheet.paste(circle(img, 44), (x + 200, cell + 43))      # feed / comment size
        d.text((x + 30, cell + 140), f"{key}  {OPTIONS[key][0]}", font=font("body", 30), fill=(20, 20, 20))
    return sheet


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) == 3 and sys.argv[1] == "choose":
        key = sys.argv[2].upper()
        shutil.copy(OUT / f"option_{key}.png", ASSETS_DIR / "profile.png")
        print(f"✓ Option {key} saved as assets/profile.png (upload this file as your Instagram profile picture)")
        sys.exit()
    OUT.mkdir(parents=True, exist_ok=True)
    imgs = {}
    for key, (name, fn) in OPTIONS.items():
        imgs[key] = fn()
        imgs[key].save(OUT / f"option_{key}.png")
        print(f"✓ option_{key}.png  {name}")
    preview_sheet(imgs).save(OUT / "preview.png")
    print("✓ preview.png")
