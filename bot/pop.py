"""'Pop' post style: bold, playful poster look (chunky headlines with hard shadows, sticker doodles,
cut-out people, big-number bursts) inspired by the reference pages. Several layouts + colour themes, so the feed
never looks repetitive. All headline text is horizontal and aligned; only small stickers are tilted.

Layouts (single hook posts):  hero  - headline on top, person/photo below (cut-out person if it cuts cleanly)
                              stat  - a giant number, headline under it
                              bands - two-tone stripes, bold black headline, photo stickers
                              photo - full-bleed photo with a colour tint and big headline
Explanation slides:           title - big title + short text
                              stat  - giant number + label
                              list  - bullet points in a rounded box
"""
from __future__ import annotations

import hashlib
import math
import random
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from bot.config import ASSETS_DIR

W, H = 1080, 1350
FONTS = ASSETS_DIR / "fonts"
SAFFRON, NAVY, CREAM, INK, WHITE = "#FF9933", "#1B2A5C", "#FFF1E3", "#0A0A0A", "#FFFFFF"
RED, GREEN, LIME, PINK, YELLOW = "#D62B1F", "#5FAE2E", "#E2F200", "#F0357A", "#FFC20E"

THEMES = {
    "saffron": dict(bg=SAFFRON, bg2="#FFB866", text=WHITE, shadow=NAVY, hl=NAVY, hl_shadow=WHITE, small=NAVY, star=CREAM, line=NAVY),
    "navy":    dict(bg=NAVY, bg2="#2B3F86", text=CREAM, shadow=INK, hl=SAFFRON, hl_shadow=INK, small=CREAM, star=SAFFRON, line=SAFFRON),
    "cream":   dict(bg=CREAM, bg2="#FFE0C2", text=NAVY, shadow=SAFFRON, hl=SAFFRON, hl_shadow=NAVY, small=NAVY, star=SAFFRON, line=NAVY),
    "red":     dict(bg=RED, bg2="#F0577F", text="#FFE3E8", shadow=INK, hl=YELLOW, hl_shadow=INK, small=CREAM, star=YELLOW, line=YELLOW),
    "green":   dict(bg=GREEN, bg2="#8BD34F", text=WHITE, shadow=INK, hl=YELLOW, hl_shadow=INK, small=INK, star=YELLOW, line=INK),
    "lime":    dict(bg=LIME, bg2="#F4FF7A", text=INK, shadow=WHITE, hl="#E6007E", hl_shadow=INK, small=INK, star="#E6007E", line=INK),
    "pink":    dict(bg=PINK, bg2="#FF86B6", text=WHITE, shadow=INK, hl=YELLOW, hl_shadow=INK, small=WHITE, star=YELLOW, line=WHITE),
    "yellow":  dict(bg=YELLOW, bg2="#FFE27A", text=NAVY, shadow=WHITE, hl=RED, hl_shadow=NAVY, small=NAVY, star=RED, line=NAVY),
}
THEMES["somber"] = dict(bg="#101215", bg2="#1A1E24", text="#F1F1F1", shadow=None, hl="#D2483D", hl_shadow=None,
                        small="#E6E6E6", star="#8A8F98", line="#8A8F98", somber=True, font="anton", numfont="anton",
                        bodyfont="body")
THEME_ORDER = [t for t in THEMES if t != "somber"]
SOMBER_WORDS = re.compile(r"\b(kill(?:ed|s|ing)?|dead|deaths?|die[sd]?|dying|fatal(?:ity|ities)?|toll|victims?|tragedy|"
                          r"earthquake|tsunami|flood(?:s|ed|ing)?|cyclone|hurricane|wildfire|landslide|disaster|"
                          r"crash(?:es|ed)?|collapse[sd]?|blast|explosion|bomb(?:ing|ed)?|attack(?:s|ed)?|massacre|"
                          r"shooting|terror\w*|airstrike|casualt\w+|trapped|famine|outbreak|"
                          r"suicide|murder(?:ed)?|rape|abuse|mourn\w*|funeral|hostage\w*|drown\w*|stampede)\b", re.I)


def is_somber(post: dict) -> bool:
    """Sad/bad news (deaths, disasters, attacks, tragedies) gets the quiet, dark theme - never the bright ones."""
    if (post.get("tone") or "").lower() == "somber":
        return True
    if (post.get("tone") or "").lower() == "normal":
        return False
    return bool(SOMBER_WORDS.search(f"{post.get('image_hook', '')} {post.get('headline', '')}"))
CATEGORY_THEMES = {"world": ["navy", "red"], "economy": ["green", "yellow", "navy"], "business": ["yellow", "navy"],
                   "tech": ["lime", "pink", "navy"], "science": ["lime", "navy"], "india": ["saffron", "green", "red"],
                   "sports": ["red", "green"], "health": ["pink", "green"], "environment": ["green", "lime"]}
LAYOUTS = ["hero", "bands", "photo"]

_FONT_FILES = {"chunk": "LilitaOne-Regular.ttf", "fat": "BowlbyOne-Regular.ttf", "hand": "Itim-Regular.ttf",
               "body": "Poppins-SemiBold.ttf", "anton": "Anton-Regular.ttf"}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / _FONT_FILES[kind]), int(size))


def _bright(hex_colour: str) -> bool:
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b > 120


def _seed(text: str) -> int:
    return int(hashlib.md5((text or "").encode()).hexdigest()[:6], 16)


def pick_theme(post: dict) -> str:
    if is_somber(post):
        return "somber"
    opts = CATEGORY_THEMES.get((post.get("category") or "").lower(), THEME_ORDER)
    return opts[_seed(post.get("image_hook")) % len(opts)]


def first_number(text: str) -> str | None:
    m = re.search(r"\d[\d.,]*\s?(?:%|percent|crore|lakh|million|billion|trillion|bn|cr)?", text, re.I)
    if not m:
        return None
    n = m.group(0).strip().rstrip(".,")
    if re.fullmatch(r"\d{1,2}", n):                          # a bare small number (a date, 'Q2', 'top 10') is not a stat
        return None
    return n if 1 <= len(n) <= 9 else None


# ----------------------------------------------------------------------------- drawing helpers
def _text_layer(text: str, f: ImageFont.FreeTypeFont, fill: str, shadow: str | None, depth: int) -> Image.Image:
    l, t, r, b = f.getbbox(text)
    pad = depth + 8
    layer = Image.new("RGBA", (int(r - l) + 2 * pad, int(b - t) + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    if shadow:
        for i in range(depth, 0, -1):
            d.text((pad - l + i, pad - t + i), text, font=f, fill=shadow)
    d.text((pad - l, pad - t), text, font=f, fill=fill)
    return layer


def _paste_rot(img: Image.Image, layer: Image.Image, cx: float, cy: float, angle: float = 0) -> None:
    if angle:
        layer = layer.rotate(angle, expand=True, resample=Image.BICUBIC)
    img.paste(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)), layer)


def star(img: Image.Image, cx: int, cy: int, r: int, fill: str, outline: str = INK, angle: float = 0) -> None:
    pts = []
    for i in range(10):
        rad = r if i % 2 == 0 else r * 0.45
        a = math.radians(angle - 90 + i * 36)
        pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
    ImageDraw.Draw(img).polygon(pts, fill=fill, outline=outline, width=max(3, r // 9))


def squiggle(img: Image.Image, x: int, y: int, w: int, color: str, amp: int = 8) -> None:
    pts = [(x + i, y + math.sin(i / 14) * amp) for i in range(0, w, 3)]
    ImageDraw.Draw(img).line(pts, fill=color, width=5, joint="curve")


def _sticker_outline(rgba: Image.Image, border: int = 14, color=(255, 255, 255)) -> Image.Image:
    room = Image.new("RGBA", (rgba.width + 4 * border, rgba.height + 4 * border), (0, 0, 0, 0))   # space for the border
    room.alpha_composite(rgba, (2 * border, 2 * border))
    rgba = room
    a = rgba.getchannel("A")
    grown = a.filter(ImageFilter.GaussianBlur(border * 0.9)).point(lambda v: 255 if v > 12 else 0).filter(ImageFilter.GaussianBlur(2))   # round (not square) border
    pad = border + 24
    out = Image.new("RGBA", (rgba.width + 2 * pad, rgba.height + 2 * pad), (0, 0, 0, 0))
    shadow = Image.new("RGBA", out.size, (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 110), (pad + 6, pad + 10), grown)
    out.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(8)))
    edge = Image.new("RGBA", rgba.size, color + (255,))
    edge.putalpha(grown)
    out.alpha_composite(edge, (pad, pad))
    out.alpha_composite(rgba, (pad, pad))
    return out


def burst(img: Image.Image, cx: int, cy: int, r: int, th: dict, text: str, angle: float = -8) -> None:
    pts = []
    for i in range(32):
        rad = r if i % 2 == 0 else r * 0.80
        a = math.radians(i * 11.25)
        pts.append((r * 1.1 + rad * math.cos(a), r * 1.1 + rad * math.sin(a)))
    lay = Image.new("RGBA", (int(r * 2.2), int(r * 2.2)), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    d.polygon([(x + 8, y + 10) for x, y in pts], fill=(0, 0, 0, 90))
    d.polygon(pts, fill=th["hl"], outline=th["small"], width=6)
    size = 150
    f = font("chunk", size)
    while f.getlength(text) > r * 1.45 and size > 50:
        size -= 6
        f = font("chunk", size)
    d.text((r * 1.1 + 4, r * 1.1 + 6), text, font=f, fill=th["shadow"], anchor="mm")
    d.text((r * 1.1, r * 1.1), text, font=f, fill=th["bg"], anchor="mm")
    _paste_rot(img, lay, cx, cy, angle)


# ----------------------------------------------------------------------------- pictures
_session = None


def cutout(photo: Image.Image) -> tuple[Image.Image, bool] | None:
    """Remove the background of a person photo. Returns (rgba, cropped_at_sides) or None if it's not a clean person."""
    global _session
    try:
        import numpy as np
        from rembg import new_session, remove
        from scipy import ndimage
        _session = _session or new_session("u2net_human_seg")
        src = photo.copy()
        src.thumbnail((1000, 1000))
        out = remove(src.convert("RGB"), session=_session).convert("RGBA")
        a = np.array(out.getchannel("A")) > 128
        lab, n = ndimage.label(a)
        if n == 0:
            return None
        sizes = ndimage.sum(a, lab, range(1, n + 1))
        keep = lab == (1 + int(np.argmax(sizes)))
        if sizes.max() < 0.85 * sizes.sum():                         # several separate blobs = not a clean person
            return None
        cover = keep.mean()
        ys, xs = np.where(keep)
        bw, bh = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
        if not 0.18 <= cover <= 0.85 or bh < 0.9 * bw:
            return None
        alpha = Image.fromarray((keep * 255).astype("uint8")).filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(1.3))
        out.putalpha(alpha)
        out = out.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
        k = max(2, keep.shape[1] // 80)
        return out, bool(keep[:, :k].any() or keep[:, -k:].any())
    except Exception as e:                                           # noqa: BLE001
        print(f"  pop: cut-out unavailable ({type(e).__name__}: {e})")
        return None


def _cover(photo: Image.Image, w: int, h: int, fy: float = 0.3) -> Image.Image:
    ratio = max(w / photo.width, h / photo.height)
    p = photo.resize((max(w, int(photo.width * ratio) + 1), max(h, int(photo.height * ratio) + 1)), Image.LANCZOS)
    x, y = (p.width - w) // 2, int((p.height - h) * fy)
    return p.crop((x, y, x + w, y + h))


def _rounded(photo: Image.Image, w: int, h: int, radius: int = 60, fy: float = 0.3, border: int = 12) -> Image.Image:
    p = _cover(photo, w, h, fy).convert("RGBA")
    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius=radius * 2, fill=255)
    p.putalpha(m.resize((w, h), Image.LANCZOS))
    return _sticker_outline(p, border=border)


def _circle(photo: Image.Image, d: int, fy: float = 0.2, border: int = 14) -> Image.Image:
    p = _cover(photo, d, d, fy).convert("RGBA")
    m = Image.new("L", (d * 4, d * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, d * 4 - 1, d * 4 - 1), fill=255)
    p.putalpha(m.resize((d, d), Image.LANCZOS))
    return _sticker_outline(p, border=border)


def _place_picture(img: Image.Image, photo: Image.Image | None, th: dict, side: str, rng: random.Random,
                   top_limit: int) -> tuple[tuple[int, int, int, int], str]:
    """Draw the story picture in the lower part. Returns (box, kind) kind = cutout|circle|rect|none."""
    if photo is None:
        return (0, H, 0, H), "none"
    cut = cutout(photo)
    if cut is not None and not cut[1]:                                # clean, uncropped person -> full cut-out
        rgba = cut[0]
        sc = min(820 / rgba.height, 760 / rgba.width)
        rgba = rgba.resize((int(rgba.width * sc), int(rgba.height * sc)), Image.LANCZOS)
        st = _sticker_outline(rgba, border=12)
        x = (W - st.width) // 2 if rgba.width > 560 else (60 if side == "left" else W - st.width - 60)
        y = H - st.height + 24
        img.paste(st, (x, max(y, top_limit - 10)), st)
        return (x, y, x + st.width, H), "cutout"
    if cut is not None:                                               # person, but photo is cropped -> portrait circle
        st = _circle(photo, 540, fy=0.12)
        x = W - st.width - 30 if side == "right" else 30
        y = H - st.height - 40
        img.paste(st, (x, y), st)
        return (x, y, x + st.width, y + st.height), "circle"
    w, h = 880, min(500 if H <= 1400 else 760, H - top_limit - 130)
    st = _rounded(photo, w, h).rotate(rng.choice([-2.5, 2]), expand=True, resample=Image.BICUBIC)
    x, y = (W - st.width) // 2, H - st.height - 95
    img.paste(st, (x, y), st)
    return (x, y, x + st.width, y + st.height), "rect"


# ----------------------------------------------------------------------------- logo / watermark
PROFILE = ASSETS_DIR / "profile_pop.png"


def make_logo(size: int = 1024) -> Image.Image:
    """The page logo (stacked 'ALL INFO FOR ALL' wordmark badge) - see bot/logos.py."""
    from bot.logos import logo_stack
    return logo_stack(size)


def logo_circle(img: Image.Image, size: int, x1: int, y0: int) -> None:
    if not PROFILE.exists():
        make_logo().save(PROFILE)
    logo = Image.open(PROFILE).convert("RGB").resize((size, size), Image.LANCZOS)
    m = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    img.paste(logo, (x1 - size, y0), m.resize((size, size), Image.LANCZOS))


# ----------------------------------------------------------------------------- headline
def _clean(w: str) -> str:
    return re.sub(r"[^\w]", "", w).upper()


def _wrap(words: list[str], f_base: ImageFont.FreeTypeFont, max_lines: int, max_h: int,
          fkind: str = "chunk") -> list[list[str]]:
    probe = font(fkind, 100)
    options = []
    for n in range(1 if len(words) < 2 else 2, max_lines + 1):
        target = sum(f_base.getlength(w + " ") for w in words) / n
        lines, cur = [], []
        for w in words:
            trial = " ".join(cur + [w])
            if cur and f_base.getlength(trial) > target * 1.12 and len(lines) < n - 1:
                lines.append(cur)
                cur = [w]
            else:
                cur.append(w)
        lines.append(cur)
        height = sum(min(220, 100 * (W - 170) / probe.getlength(" ".join(l))) for l in lines)
        options.append((height, lines))
    fitting = [o for o in options if o[0] <= max_h]
    return (max(fitting, key=lambda o: o[0]) if fitting else min(options, key=lambda o: o[0]))[1]


def draw_headline(img: Image.Image, text: str, highlights: list[str], th: dict, top: int, max_h: int,
                  fkind: str | None = None, colors: dict | None = None) -> int:
    """Horizontal, centred poster headline; each line sized to span the width. Returns the bottom y."""
    fkind = fkind or th.get("font", "chunk")
    c = {"text": th["text"], "shadow": th["shadow"], "hl": th["hl"], "hl_shadow": th["hl_shadow"]}
    c.update(colors or {})
    words = text.upper().split()
    hl = {_clean(h) for h in highlights}
    lines = _wrap(words, font(fkind, 200), 5, max_h, fkind)
    layers, total = [], 0
    for line in lines:
        wlen = font(fkind, 100).getlength(" ".join(line))
        size = max(70, min(220, 100 * (W - 170) / wlen))
        f = font(fkind, size)
        depth = max(4, int(size * 0.05)) if c["shadow"] else 0
        parts, x = [], 0
        for w in line:
            is_hl = _clean(w) in hl
            lay = _text_layer(w, f, c["hl"] if is_hl else c["text"], c["hl_shadow"] if is_hl else c["shadow"], depth)
            parts.append((lay, x))
            x += lay.width + int(size * 0.18) - 2 * (depth + 8)
        row = Image.new("RGBA", (x + 20, max(p.height for p, _ in parts)), (0, 0, 0, 0))
        for lay, px in parts:
            row.alpha_composite(lay, (px, (row.height - lay.height) // 2))
        if row.width > W - 70:
            k = (W - 70) / row.width
            row = row.resize((int(row.width * k), int(row.height * k)), Image.LANCZOS)
            size = int(size * k)
        layers.append((row, size))
        total += size
    scale = min(1.0, max_h / max(total, 1))
    y = top
    for row, size in layers:
        if scale < 1:
            row = row.resize((int(row.width * scale), int(row.height * scale)), Image.LANCZOS)
        h = int(size * scale)
        img.paste(row, ((W - row.width) // 2, int(y + h / 2 - row.height / 2)), row)
        y += h
    return int(y)


def kicker(img: Image.Image, text: str, th: dict, x: int, y: int) -> None:
    d = ImageDraw.Draw(img)
    fk = th.get("font", "chunk")
    f = font(fk, 38 if fk == "chunk" else 34)
    w = f.getlength(text.upper()) + 56
    d.rounded_rectangle((x, y, x + w, y + 66), radius=33, fill=th["small"])
    d.text((x + w / 2, y + 35), text.upper(), font=f, fill=th["bg"], anchor="mm")


def explanation_note(img: Image.Image, th: dict, cx: int, cy: int, text: str = "Explanation below",
                     size: int = 46, color: str | None = None) -> None:
    emoji = ASSETS_DIR / "emoji_point_down.png"
    if th.get("somber"):                                              # quiet, straight, no handwriting
        f = font("body", max(28, int(size * 0.7)))
        text = text.replace("\n", " ")
        tw = f.getlength(text)
        e = max(28, int(size * 0.7))
        x0 = cx - (tw + e + 12) / 2
        ImageDraw.Draw(img).text((x0, cy), text, font=f, fill=th["small"], anchor="lm")
        if emoji.exists():
            img.paste(Image.open(emoji).convert("RGBA").resize((e, e), Image.LANCZOS), (int(x0 + tw + 12), int(cy - e / 2)),
                      Image.open(emoji).convert("RGBA").resize((e, e), Image.LANCZOS))
        return
    f = font("hand", size)
    rows = text.split("\n")
    lh = int(size * 1.25)
    width = int(max(f.getlength(r) for r in rows)) + size + 40
    lay = Image.new("RGBA", (width, lh * len(rows) + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for i, r in enumerate(rows):
        d.text((0, lh * i + lh // 2 + 8), r, font=f, fill=color or th["small"], anchor="lm")
    if emoji.exists():
        e = Image.open(emoji).convert("RGBA").resize((size, size), Image.LANCZOS)
        lay.alpha_composite(e, (int(f.getlength(rows[-1])) + 14, lh * (len(rows) - 1) + 8))
    _paste_rot(img, lay, cx, cy, -2)


def _finish(img: Image.Image, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=94)
    return out


# ----------------------------------------------------------------------------- single-post layouts
def _hero(post, photo, th, out, rng):
    img = Image.new("RGB", (W, H), th["bg"])
    bottom = draw_headline(img, post["image_hook"], post.get("highlight_words", []), th, top=175, max_h=540)
    side = rng.choice(["left", "right"])
    box, kind = _place_picture(img, photo, th, side, rng, top_limit=bottom + 30)
    star(img, 70 if side == "right" else W - 70, bottom + 60, 32, th["star"], angle=rng.randint(-20, 20))
    num = first_number(post["image_hook"])
    if kind in ("cutout", "circle"):
        bx = 270 if (box[0] + box[2]) / 2 > W / 2 else (W - 270)
        if num and len(num) <= 6:
            burst(img, bx, 1010, 205, th, num)
            explanation_note(img, th, bx, H - 90)
        else:
            explanation_note(img, th, bx, 1030, "Explanation\nbelow", size=62)
            squiggle(img, bx - 150, 1150, 300, th["line"], amp=10)
    else:
        explanation_note(img, th, W // 2, H - 60)
        squiggle(img, W // 2 - 140, H - 20, 280, th["line"])
        star(img, W - 80, H - 70, 28, th["star"], angle=15)
    kicker(img, post.get("category") or "news", th, 44, 60)
    logo_circle(img, 120, W - 40, 40)
    return _finish(img, out)


def _stat(post, photo, th, out, rng):
    num = first_number(post["image_hook"])
    img = Image.new("RGB", (W, H), th["bg"])
    kicker(img, post.get("category") or "news", th, 44, 60)
    logo_circle(img, 120, W - 40, 40)
    size = 330
    f = font("fat", size)
    while f.getlength(num) > W - 140 and size > 120:
        size -= 10
        f = font("fat", size)
    lay = _text_layer(num, f, th["hl"], th["hl_shadow"], int(size * 0.045))
    img.paste(lay, ((W - lay.width) // 2, 190), lay)
    bottom = draw_headline(img, post["image_hook"], post.get("highlight_words", []), th, top=190 + lay.height + 10, max_h=420)
    if photo is not None:
        st = _circle(photo, 270)
        img.paste(st, (W - st.width - 25, H - st.height - 20), st)
    explanation_note(img, th, 330, H - 110, size=54)
    squiggle(img, 190, H - 55, 280, th["line"])
    star(img, 80, bottom + 40, 30, th["star"], angle=-12)
    return _finish(img, out)


def _bands(post, photo, th, out, rng):
    img = Image.new("RGB", (W, H), th["bg"])
    d = ImageDraw.Draw(img)
    d.rectangle((0, int(H * 0.40), W, int(H * 0.72)), fill=th["bg2"])               # two-tone stripe, like the India-US post
    kicker(img, post.get("category") or "news", th, 44, 60)
    logo_circle(img, 120, W - 40, 40)
    ink = INK if th["bg"] in (YELLOW, LIME, CREAM, SAFFRON) else WHITE
    bottom = draw_headline(img, post["image_hook"], post.get("highlight_words", []), th, top=180, max_h=560, fkind="fat",
                           colors={"text": ink, "shadow": None, "hl": th["hl"] if th["hl"] != ink else RED, "hl_shadow": ink})
    if photo is not None:
        gray = ImageOps.autocontrast(ImageOps.grayscale(photo)).convert("RGB")
        st = _rounded(gray, 560, 430, radius=40).rotate(-3, expand=True, resample=Image.BICUBIC)
        img.paste(st, (40, H - st.height - 40), st)
        st2 = _circle(photo, 330, fy=0.25)
        img.paste(st2, (W - st2.width - 35, H - st2.height - 70), st2)
    bar = font("hand", 44)
    text = "Explanation below"
    bw = bar.getlength(text) + 110
    d.rectangle((W - bw - 30, 1245, W - 30, 1320), fill=INK)
    d.text((W - bw - 30 + 36, 1283), text, font=bar, fill=WHITE, anchor="lm")
    e = Image.open(ASSETS_DIR / "emoji_point_down.png").convert("RGBA").resize((44, 44), Image.LANCZOS)
    img.paste(e, (int(W - 30 - 62), 1261), e)
    star(img, 90, bottom + 40, 30, th["star"], angle=-10)
    return _finish(img, out)


def _photo(post, photo, th, out, rng):
    if photo is None:
        return _hero(post, photo, th, out, rng)
    img = _cover(photo, W, H, 0.3).convert("RGB")
    tint = Image.new("RGB", (W, H), th["bg"])
    img = Image.blend(ImageEnhance.Contrast(ImageOps.grayscale(img).convert("RGB")).enhance(1.1), tint, 0.62)
    grad = Image.new("L", (W, H), 0)
    gd = ImageDraw.Draw(grad)
    for y in range(H):
        gd.line((0, y, W, y), fill=int(210 * min(1, max(0, (y - H * 0.28) / (H * 0.5)))))
    img.paste(Image.new("RGB", (W, H), INK), (0, 0), grad)
    kicker(img, post.get("category") or "news", th, 44, 60)
    logo_circle(img, 120, W - 40, 40)
    draw_headline(img, post["image_hook"], post.get("highlight_words", []), th, top=H - 215 - 560, max_h=560,
                  colors={"text": WHITE, "shadow": INK, "hl": th["hl"] if _bright(th["hl"]) else YELLOW, "hl_shadow": INK})
    d = ImageDraw.Draw(img)
    f = font("hand", 46)
    text = "Explanation below"
    pw = f.getlength(text) + 110
    d.rounded_rectangle(((W - pw) / 2, H - 150, (W + pw) / 2, H - 70), radius=40, fill=WHITE)
    d.text(((W - pw) / 2 + 36, H - 109), text, font=f, fill=INK, anchor="lm")
    e = Image.open(ASSETS_DIR / "emoji_point_down.png").convert("RGBA").resize((46, 46), Image.LANCZOS)
    img.paste(e, (int((W + pw) / 2 - 70), H - 132), e)
    star(img, 80, 200, 30, th["star"], angle=-12)
    return _finish(img, out)


def _somber(post, photo, th, out, rng):
    """Quiet layout for sad news: dark grayscale photo, plain white condensed headline, one thin red rule. No doodles."""
    if photo is not None:
        img = _cover(photo, W, H, 0.3).convert("RGB")
        img = ImageEnhance.Contrast(ImageOps.grayscale(img).convert("RGB")).enhance(1.05)
        img = Image.blend(img, Image.new("RGB", (W, H), th["bg"]), 0.55)
        grad = Image.new("L", (W, H), 0)
        gd = ImageDraw.Draw(grad)
        for y in range(H):
            gd.line((0, y, W, y), fill=int(235 * min(1, max(0, (y - H * 0.25) / (H * 0.55)))))
        img.paste(Image.new("RGB", (W, H), th["bg"]), (0, 0), grad)
    else:
        img = Image.new("RGB", (W, H), th["bg"])
    kicker(img, post.get("category") or "news", th, 44, 60)
    logo_circle(img, 120, W - 40, 40)
    scratch = Image.new("RGB", (W, H), th["bg"])
    hh = draw_headline(scratch, post["image_hook"], post.get("highlight_words", []), th, top=0, max_h=520)
    top = H - 230 - hh
    draw_headline(img, post["image_hook"], post.get("highlight_words", []), th, top=top, max_h=520)
    ImageDraw.Draw(img).rectangle((W // 2 - 60, top - 34, W // 2 + 60, top - 28), fill=th["hl"])
    explanation_note(img, th, W // 2, H - 110, size=50)
    return _finish(img, out)


def render_pop_single(post: dict, photo: Image.Image | None, out: Path, theme: str | None = None,
                      layout: str | None = None) -> Path:
    th = THEMES[theme or pick_theme(post)]
    rng = random.Random(_seed(post["image_hook"]))
    if th.get("somber"):
        return _somber(post, photo, th, out, rng)
    layout = layout or rng.choice(LAYOUTS)
    if layout == "stat" and not first_number(post["image_hook"]):
        layout = "hero"
    return {"hero": _hero, "stat": _stat, "bands": _bands, "photo": _photo}[layout](post, photo, th, out, rng)


# ----------------------------------------------------------------------------- explanation slides
def _body_text(img, text, th, y, max_y):
    d = ImageDraw.Draw(img)
    f, lines = None, []
    for size in range(54, 30, -2):
        f = font(th.get("bodyfont", "hand"), size - (10 if th.get("somber") else 0))
        lines, cur = [], ""
        for w in text.split():
            t = f"{cur} {w}".strip()
            if f.getlength(t) > W - 170 and cur:
                lines.append(cur)
                cur = w
            else:
                cur = t
        lines.append(cur)
        if len(lines) * size * 1.4 <= max_y - y:
            break
    for line in lines:
        d.text((W / 2, y), line, font=f, fill=th["small"], anchor="ma")
        y += int(f.size * 1.4)
    return y


def render_pop_slide(post: dict, slide: dict, n: int, total: int, out: Path, theme: str | None = None,
                     variant: str | None = None) -> Path:
    th = THEMES[theme or pick_theme(post)]
    img = Image.new("RGB", (W, H), th["bg"])
    kicker(img, slide["label"], th, 60, 70)
    logo_circle(img, 108, W - 40, 50)
    num = first_number(slide["title"] + " " + slide["text"])
    sentences = [s.strip().rstrip(".") for s in re.split(r"(?<=[.!?])\s+", slide["text"]) if s.strip()]
    variant = variant or ("stat" if (num and n % 2 == 1) else "list" if (n % 2 == 0 and len(sentences) >= 2) else "title")
    hl = [w for w in slide["title"].split() if re.search(r"\d", w)] or slide["title"].split()[-1:]
    if variant == "stat" and num:
        size = 300
        f = font(th.get("numfont", "fat"), size)
        while f.getlength(num) > W - 140 and size > 120:
            size -= 10
            f = font(th.get("numfont", "fat"), size)
        lay = _text_layer(num, f, th["hl"], th["hl_shadow"], int(size * 0.045) if th["hl_shadow"] else 0)
        img.paste(lay, ((W - lay.width) // 2, 220), lay)
        b = draw_headline(img, slide["title"], hl, th, top=220 + lay.height + 20, max_h=330)
        _body_text(img, slide["text"], th, b + 40, H - 190)
    elif variant == "list":
        b = draw_headline(img, slide["title"], hl, th, top=200, max_h=360)
        box_top = b + 50
        d = ImageDraw.Draw(img)
        f = font("body", 36) if th.get("somber") else font("hand", 44)
        wrapped = []
        for p in sentences[:4]:
            lines, cur = [], ""
            for w in p.split():
                t = f"{cur} {w}".strip()
                if f.getlength(t) > W - 260 and cur:
                    lines.append(cur)
                    cur = w
                else:
                    cur = t
            lines.append(cur)
            wrapped.append(lines)
        content_h = sum(len(l) * 56 + 16 for l in wrapped) + 50
        d.rounded_rectangle((60, box_top, W - 60, min(H - 170, box_top + content_h + 20)), radius=44, fill=th["bg2"],
                            outline=th["small"], width=5)
        yy = box_top + 40
        for lines in wrapped:
            d.ellipse((100, yy + 14, 124, yy + 38), fill=th["hl"], outline=th["small"], width=4)
            for ln in lines:
                d.text((150, yy), ln, font=f, fill=th["small"])
                yy += 56
            yy += 16
    else:
        b = draw_headline(img, slide["title"], hl, th, top=210, max_h=520)
        _body_text(img, slide["text"], th, max(b + 50, 780), H - 190)
    if not th.get("somber"):
        star(img, 90, 760, 30, th["star"], angle=-12)
        star(img, W - 90, H - 215, 34, th["star"], angle=14)
    ImageDraw.Draw(img).text((60, H - 80), f"{n}/{total}", font=font(th.get("font", "chunk"), 40), fill=th["small"], anchor="ls")
    explanation_note(img, th, W - 300, H - 90, "Swipe") if n < total else explanation_note(img, th, W - 330, H - 90)
    return _finish(img, out)


# ----------------------------------------------------------------------------- bot entry points
def render_pop_roundup_cover(items: list, out: Path) -> Path:
    """Cover for the 24 h recap: big question headline + up to 3 round story photos."""
    th = THEMES["navy"]
    img = Image.new("RGB", (W, H), th["bg"])
    kicker(img, "DAILY ROUNDUP", th, 44, 60)
    logo_circle(img, 120, W - 40, 40)
    draw_headline(img, "WHAT HAPPENED AROUND THE WORLD IN THE LAST 24 HOURS?", ["WORLD", "24", "HOURS?"], th,
                  top=190, max_h=520)
    photos = [ph["main"] for _, ph in items if ph.get("main")][:3]
    xs = {1: [W // 2], 2: [300, 780], 3: [200, 540, 880]}.get(len(photos), [])
    for x, ph in zip(xs, photos):
        st = _circle(ph.open(), 300 if len(photos) == 3 else 380, fy=0.2)
        img.paste(st, (x - st.width // 2, 800), st)
    explanation_note(img, th, W // 2, H - 80, "Swipe for the stories")
    star(img, 80, 760, 30, th["star"], angle=-12)
    star(img, W - 80, 1230, 30, th["star"], angle=14)
    return _finish(img, out)


def render_reel_cover(post: dict, photo, out: Path, theme: str | None = None) -> Path:
    """The same hook image drawn natively at 9:16 (1080x1920) for the Reel. Instagram covers the bottom of a Reel
    with its caption/buttons, so the design is laid out in the top 1690 px and the last 230 px just continue the background."""
    global H
    old, H = H, 1690
    try:
        tmp = render_pop_single(post, photo, out, theme)
    finally:
        H = old
    img = Image.open(tmp).convert("RGB")
    full = Image.new("RGB", (W, 1920))
    full.paste(img, (0, 0))
    full.paste(img.crop((0, img.height - 1, W, img.height)).resize((W, 1920 - img.height)), (0, img.height))
    full.save(out, quality=95)
    return out


def build_post_pop(post: dict | None, kind: str, out_dir: Path, others: list[dict] | None = None) -> dict:
    """Same contract as render.build_post: returns {"images": [...], "credits": [...]}."""
    from bot.photos import photos_for_post
    out_dir.mkdir(parents=True, exist_ok=True)
    credits: list[str] = []

    def used(ph):
        for p in [ph.get("main")] + ph.get("insets", []):
            if p and p.credit:
                credits.append(p.credit)

    def pic(ph):
        return ph["main"].open() if ph.get("main") else None

    if kind == "roundup":
        items = [(p, photos_for_post(p)) for p in (others or [])]
        images = [render_pop_roundup_cover(items, out_dir / "01_cover.jpg")]
        for i, (p, ph) in enumerate(items, 2):
            used(ph)
            images.append(render_pop_single(p, pic(ph), out_dir / f"{i:02}_story.jpg"))
        return {"images": images, "credits": list(dict.fromkeys(credits))}

    ph = photos_for_post(post)
    used(ph)
    reel_image = str(render_reel_cover(post, pic(ph), out_dir / "reel_cover.jpg"))
    if kind == "single":
        return {"images": [render_pop_single(post, pic(ph), out_dir / "01_post.jpg")], "credits": credits,
                "reel_image": reel_image}
    theme = pick_theme(post)                                             # deep dive: every slide shares the cover's theme
    images = [render_pop_single(post, pic(ph), out_dir / "01_cover.jpg", theme)]
    slides = post.get("slides", [])[:4]
    for i, sl in enumerate(slides, 2):
        images.append(render_pop_slide(post, sl, i, len(slides) + 1, out_dir / f"{i:02}_slide.jpg", theme))
    return {"images": images, "credits": list(dict.fromkeys(credits)), "reel_image": reel_image}
