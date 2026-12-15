"""Instagram highlight covers in the page's style. Run: python -m bot.covers  -> output/covers/*.png (1080x1920).
Instagram shows only the centred circle, so everything lives inside the middle 1080x1080."""
from __future__ import annotations

import math

from PIL import Image, ImageDraw

from bot.config import OUTPUT_DIR
from bot.pop import THEMES, font, star

W, H = 1080, 1920
CX, CY = W // 2, H // 2 - 40
INK = "#16161A"


def _icon_check(d, th):
    d.ellipse((CX - 230, CY - 330, CX + 230, CY + 130), fill=th["hl"], outline=INK, width=10)
    d.line([(CX - 120, CY - 90), (CX - 25, CY + 5), (CX + 130, CY - 190)], fill="#FFFFFF", width=64, joint="curve")


def _icon_india(d, th):
    x0, y0, x1, y1 = CX - 270, CY - 290, CX + 270, CY + 90
    d.rounded_rectangle((x0 + 12, y0 + 12, x1 + 12, y1 + 12), radius=34, fill=INK)
    d.rounded_rectangle((x0, y0, x1, y1), radius=34, fill="#FFFFFF", outline=INK, width=8)
    h = (y1 - y0) / 3
    d.rounded_rectangle((x0 + 4, y0 + 4, x1 - 4, y0 + h), radius=30, fill="#FF9933")
    d.rectangle((x0 + 4, y0 + h - 30, x1 - 4, y0 + h), fill="#FF9933")
    d.rounded_rectangle((x0 + 4, y1 - h, x1 - 4, y1 - 4), radius=30, fill="#138808")
    d.rectangle((x0 + 4, y1 - h, x1 - 4, y1 - h + 30), fill="#138808")
    cy = (y0 + y1) / 2
    d.ellipse((CX - 62, cy - 62, CX + 62, cy + 62), outline="#1E3A9A", width=10)
    for i in range(12):
        a = math.radians(i * 30)
        d.line((CX, cy, CX + 58 * math.cos(a), cy + 58 * math.sin(a)), fill="#1E3A9A", width=5)


def _icon_world(d, th):
    r = 215
    cy = CY - 100
    d.ellipse((CX - r + 12, cy - r + 12, CX + r + 12, cy + r + 12), fill=INK)
    d.ellipse((CX - r, cy - r, CX + r, cy + r), fill=th["hl"], outline=INK, width=10)
    for k in (0.62, 0.3):
        d.ellipse((CX - r * k, cy - r, CX + r * k, cy + r), outline="#FFFFFF", width=10)
    d.line((CX, cy - r, CX, cy + r), fill="#FFFFFF", width=10)
    for dy in (-0.45, 0, 0.45):
        y = cy + r * dy
        w = math.sqrt(max(r * r - (r * dy) ** 2, 0))
        d.line((CX - w, y, CX + w, y), fill="#FFFFFF", width=10)


def _icon_tech(d, th):
    s = 200
    cy = CY - 100
    for i in range(-2, 3):
        o = i * 70
        d.rounded_rectangle((CX + o - 14, cy - s - 50, CX + o + 14, cy - s + 10), radius=8, fill=INK)
        d.rounded_rectangle((CX + o - 14, cy + s - 10, CX + o + 14, cy + s + 50), radius=8, fill=INK)
        d.rounded_rectangle((CX - s - 50, cy + o - 14, CX - s + 10, cy + o + 14), radius=8, fill=INK)
        d.rounded_rectangle((CX + s - 10, cy + o - 14, CX + s + 50, cy + o + 14), radius=8, fill=INK)
    d.rounded_rectangle((CX - s + 12, cy - s + 12, CX + s + 12, cy + s + 12), radius=44, fill=INK)
    d.rounded_rectangle((CX - s, cy - s, CX + s, cy + s), radius=44, fill=th["hl"], outline=INK, width=10)
    d.rounded_rectangle((CX - 95, cy - 95, CX + 95, cy + 95), radius=22, outline="#FFFFFF", width=12)
    d.text((CX, cy + 4), "AI", font=font("fat", 120), fill="#FFFFFF", anchor="mm")


def _icon_money(d, th):
    r = 215
    cy = CY - 100
    d.ellipse((CX - r + 12, cy - r + 12, CX + r + 12, cy + r + 12), fill=INK)
    d.ellipse((CX - r, cy - r, CX + r, cy + r), fill="#FFC20E", outline=INK, width=10)
    d.ellipse((CX - r + 38, cy - r + 38, CX + r - 38, cy + r - 38), outline=INK, width=8)
    d.text((CX, cy + 6), "₹", font=font("body", 270), fill=INK, anchor="mm")


def _icon_explained(d, th):
    cy = CY - 100
    box = (CX - 260, cy - 215, CX + 260, cy + 165)
    d.rounded_rectangle((box[0] + 12, box[1] + 12, box[2] + 12, box[3] + 12), radius=80, fill=INK)
    d.polygon([(CX - 130 + 12, cy + 150 + 12), (CX - 160 + 12, cy + 290 + 12), (CX - 10 + 12, cy + 160 + 12)], fill=INK)
    d.rounded_rectangle(box, radius=80, fill="#FFFFFF", outline=INK, width=10)
    d.polygon([(CX - 130, cy + 150), (CX - 160, cy + 290), (CX - 10, cy + 160)], fill="#FFFFFF", outline=INK)
    d.rectangle((CX - 150, cy + 130, CX - 20, cy + 162), fill="#FFFFFF")
    d.text((CX, cy - 25), "?", font=font("fat", 330), fill=INK, anchor="mm")


COVERS = [  # label, theme, icon
    ("EXPLAINED", "yellow", _icon_explained),
    ("INDIA", "saffron", _icon_india),
    ("WORLD", "navy", _icon_world),
    ("TECH", "green", _icon_tech),
    ("MONEY", "pink", _icon_money),
    ("VERIFIED", "red", _icon_check),
]


def make_cover(label: str, theme: str, icon) -> Image.Image:
    th = THEMES[theme]
    img = Image.new("RGB", (W, H), th["bg"])
    d = ImageDraw.Draw(img)
    icon(d, th)
    f = font("fat", 118)
    while f.getlength(label) > 760:
        f = font("fat", f.size - 6)
    ty = CY + 330
    d.text((CX + 7, ty + 7), label, font=f, fill=th.get("shadow") or INK, anchor="mm")
    d.text((CX, ty), label, font=f, fill=th["text"], anchor="mm")
    star(img, CX - 330, CY - 330, 34, th["star"], angle=-12)
    star(img, CX + 330, CY + 90, 30, th["star"], angle=14)
    return img


if __name__ == "__main__":
    out = OUTPUT_DIR / "covers"
    out.mkdir(parents=True, exist_ok=True)
    tiles = []
    for label, theme, icon in COVERS:
        im = make_cover(label, theme, icon)
        im.save(out / f"{label.lower()}.png")
        sq = im.crop((0, (H - W) // 2, W, (H - W) // 2 + W)).resize((300, 300))
        m = Image.new("L", (300, 300), 0)
        ImageDraw.Draw(m).ellipse((0, 0, 299, 299), fill=255)
        t = Image.new("RGB", (300, 300), "#101215")
        t.paste(sq, (0, 0), m)
        tiles.append(t)
    sheet = Image.new("RGB", (len(tiles) * 320 + 20, 340), "#101215")
    for i, t in enumerate(tiles):
        sheet.paste(t, (20 + i * 320, 20))
    sheet.save(out / "preview.png")
    print("ok")
