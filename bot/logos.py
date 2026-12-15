"""Logo concepts for the page (profile picture). Each returns a square RGB image; Instagram crops it to a circle.
Run `python -m bot.logos` to write previews to output/logos/."""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

from bot.config import ASSETS_DIR, OUTPUT_DIR
from bot.pop import font, star

GOLD = "#FFC20E"


def _disc(s: int, c1: str, c2: str) -> Image.Image:
    """Square image with a soft radial gradient from c1 (centre) to c2 (edge)."""
    img = Image.new("RGB", (s, s), c2)
    d = ImageDraw.Draw(img)
    a = tuple(int(c1[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(c2[i:i + 2], 16) for i in (1, 3, 5))
    steps = 60
    for i in range(steps, 0, -1):
        t = i / steps
        col = tuple(int(a[k] * (1 - t) + b[k] * t) for k in range(3))
        r = s * 0.72 * t
        d.ellipse((s / 2 - r, s * 0.42 - r, s / 2 + r, s * 0.42 + r), fill=col)
    return img


def _fit(text: str, kind: str, width: float, start: int = 400):
    f = font(kind, start)
    k = width / f.getlength(text)
    return font(kind, int(start * k))


def logo_stack(size: int = 1024) -> Image.Image:
    """A: stacked wordmark badge - 'ALL / INFO / FOR ALL' in heavy type, like a news-channel ident."""
    s = size * 2
    img = _disc(s, "#2A4FE8", "#0F2A9A")
    d = ImageDraw.Draw(img)
    d.ellipse((s * 0.045, s * 0.045, s * 0.955, s * 0.955), outline="#FFFFFF", width=int(s * 0.014))
    cx = s / 2
    f1 = _fit("ALL", "fat", s * 0.50)
    f2 = _fit("INFO", "fat", s * 0.62)
    f3 = _fit("FOR ALL", "anton", s * 0.47)
    d.text((cx + s * 0.012, s * 0.325 + s * 0.012), "ALL", font=f1, fill="#0A1C6E", anchor="mm")
    d.text((cx, s * 0.325), "ALL", font=f1, fill="#FFFFFF", anchor="mm")
    d.text((cx + s * 0.012, s * 0.515 + s * 0.012), "INFO", font=f2, fill="#0A1C6E", anchor="mm")
    d.text((cx, s * 0.515), "INFO", font=f2, fill=GOLD, anchor="mm")
    d.rectangle((s * 0.27, s * 0.625, s * 0.73, s * 0.638), fill="#FFFFFF")
    d.text((cx, s * 0.725), "FOR ALL", font=f3, fill="#FFFFFF", anchor="mm")
    return img.resize((size, size), Image.LANCZOS)


def logo_split_a(size: int = 1024) -> Image.Image:
    """B: geometric two-tone 'A' built from two leaning bars (white + gold) with a bar between - modern, abstract."""
    s = size * 2
    img = _disc(s, "#13A89A", "#07504B")
    d = ImageDraw.Draw(img)
    d.ellipse((s * 0.045, s * 0.045, s * 0.955, s * 0.955), outline="#FFFFFF", width=int(s * 0.014))

    def P(pts):
        return [(x * s, y * s) for x, y in pts]
    left = [(0.17, 0.80), (0.335, 0.80), (0.555, 0.20), (0.445, 0.20)]
    right = [(0.665, 0.80), (0.83, 0.80), (0.555, 0.20), (0.445, 0.20)]
    d.polygon([(x * s + s * 0.014, y * s + s * 0.018) for x, y in left], fill="#043A36")
    d.polygon([(x * s + s * 0.014, y * s + s * 0.018) for x, y in right], fill="#043A36")
    d.polygon(P(left), fill="#FFFFFF")
    d.polygon(P(right), fill=GOLD)
    d.polygon(P([(0.385, 0.64), (0.615, 0.64), (0.64, 0.715), (0.36, 0.715)]), fill="#07504B")   # gap behind bar
    d.polygon(P([(0.395, 0.655), (0.605, 0.655), (0.628, 0.70), (0.372, 0.70)]), fill="#FFFFFF")
    return img.resize((size, size), Image.LANCZOS)


def logo_bubble(size: int = 1024) -> Image.Image:
    """C: speech-bubble (news / conversation) with a heavy 'A' cut into it and a gold spark."""
    s = size * 2
    img = _disc(s, "#5A3FE0", "#2B1A94")
    d = ImageDraw.Draw(img)
    d.ellipse((s * 0.045, s * 0.045, s * 0.955, s * 0.955), outline="#FFFFFF", width=int(s * 0.014))
    box = (s * 0.20, s * 0.20, s * 0.80, s * 0.70)
    d.rounded_rectangle((box[0] + s * 0.015, box[1] + s * 0.02, box[2] + s * 0.015, box[3] + s * 0.02), radius=int(s * 0.11), fill="#1B0F6B")
    d.polygon([(s * 0.30 + s * 0.015, s * 0.66 + s * 0.02), (s * 0.30 + s * 0.015, s * 0.82 + s * 0.02), (s * 0.46 + s * 0.015, s * 0.67 + s * 0.02)], fill="#1B0F6B")
    d.rounded_rectangle(box, radius=int(s * 0.11), fill="#FFFFFF")
    d.polygon([(s * 0.30, s * 0.66), (s * 0.30, s * 0.82), (s * 0.46, s * 0.67)], fill="#FFFFFF")
    f = font("fat", int(s * 0.36))
    d.text((s / 2, s * 0.455), "A", font=f, fill="#2B1A94", anchor="mm")
    star(img, int(s * 0.745), int(s * 0.255), int(s * 0.075), GOLD, outline="#FFFFFF", angle=10)
    return img.resize((size, size), Image.LANCZOS)


LOGOS = {"a_stack": logo_stack, "b_split_a": logo_split_a, "c_bubble": logo_bubble}


if __name__ == "__main__":
    out = OUTPUT_DIR / "logos"
    out.mkdir(parents=True, exist_ok=True)
    for name, fn in LOGOS.items():
        fn().save(out / f"{name}.png")
        print(out / f"{name}.png")
