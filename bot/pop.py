"""'Pop' post style: bold playful poster look (chunky tilted headlines, hard shadows, sticker doodles,
cut-out people) in the saffron brand palette. Inspired by the reference pages' colourful government-explainer posts.

Palette stays anchored on the ONE brand saffron (#FF9933) with navy + cream as supporting colours.
Three themes: saffron / navy / cream. A cut-out person (background removed) is used when the main photo has one,
otherwise the photo becomes a tilted white-bordered sticker.
"""
from __future__ import annotations

import hashlib
import math
import random
import re
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from bot.config import ASSETS_DIR

W, H = 1080, 1350
FONTS = ASSETS_DIR / "fonts"
SAFFRON, NAVY, CREAM, INK, WHITE = "#FF9933", "#1B2A5C", "#FFF1E3", "#0A0A0A", "#FFFFFF"

THEMES = {
    "saffron": dict(bg=SAFFRON, text=WHITE, shadow=NAVY, hl=NAVY, hl_shadow=WHITE, small=NAVY, star=CREAM, line=NAVY),
    "navy": dict(bg=NAVY, text=CREAM, shadow=INK, hl=SAFFRON, hl_shadow=INK, small=CREAM, star=SAFFRON, line=SAFFRON),
    "cream": dict(bg=CREAM, text=NAVY, shadow=SAFFRON, hl=SAFFRON, hl_shadow=NAVY, small=NAVY, star=SAFFRON, line=NAVY),
}
THEME_ORDER = ["saffron", "navy", "cream"]

_FONT_FILES = {"chunk": "LilitaOne-Regular.ttf", "fat": "BowlbyOne-Regular.ttf", "hand": "Itim-Regular.ttf",
               "body": "Poppins-SemiBold.ttf"}


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / _FONT_FILES[kind]), int(size))


# ----------------------------------------------------------------------------- drawing helpers
def _text_layer(text: str, f: ImageFont.FreeTypeFont, fill: str, shadow: str | None, depth: int) -> Image.Image:
    """Transparent tile with the text plus a solid 'extruded' hard shadow (down-right)."""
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
    """White sticker edge + soft shadow around a cut-out."""
    a = rgba.getchannel("A")
    grown = a.filter(ImageFilter.MaxFilter(border * 2 + 1)).filter(ImageFilter.GaussianBlur(2))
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


# ----------------------------------------------------------------------------- cut-outs
_session = None


def cutout(photo: Image.Image) -> Image.Image | None:
    """Remove the background if the photo is mainly a person; None if it isn't (or rembg is unavailable)."""
    global _session
    try:
        from rembg import new_session, remove
        _session = _session or new_session("u2net_human_seg")
        photo = photo.copy()
        photo.thumbnail((900, 900))
        out = remove(photo.convert("RGB"), session=_session).convert("RGBA")
    except Exception as e:                                         # noqa: BLE001
        print(f"  pop: cut-out unavailable ({type(e).__name__})")
        return None
    a = out.getchannel("A")
    cover = sum(1 for v in a.resize((64, 64)).getdata() if v > 128) / 4096
    try:                                         # keep only the biggest blob (drops stray background bits)
        import numpy as np
        from scipy import ndimage
        arr = np.array(a) > 128
        lab, n = ndimage.label(arr)
        if n > 1:
            sizes = ndimage.sum(arr, lab, range(1, n + 1))
            keep = lab == (1 + int(np.argmax(sizes)))
            out.putalpha(Image.fromarray((keep * np.array(a)).astype("uint8")))
    except Exception:                            # noqa: BLE001
        pass
    bbox = out.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
    if not bbox or not 0.12 <= cover <= 0.80:
        return None
    return out.crop(bbox)


def _sticker_photo(photo: Image.Image, w: int, h: int) -> Image.Image:
    """Photo as a rounded white-bordered sticker."""
    ratio = max(w / photo.width, h / photo.height)
    p = photo.resize((int(photo.width * ratio) + 1, int(photo.height * ratio) + 1), Image.LANCZOS)
    p = p.crop(((p.width - w) // 2, int((p.height - h) * 0.25), (p.width - w) // 2 + w, int((p.height - h) * 0.25) + h))
    mask = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius=70, fill=255)
    rgba = p.convert("RGBA")
    rgba.putalpha(mask.resize((w, h), Image.LANCZOS))
    return _sticker_outline(rgba, border=12)


# ----------------------------------------------------------------------------- logo / watermark
PROFILE = ASSETS_DIR / "profile_pop.png"


def make_logo(size: int = 1024) -> Image.Image:
    """Saffron disc, chunky cream 'i' (rounded stem + star dot) with navy hard shadow, sparkles, navy ring."""
    s = size
    img = Image.new("RGB", (s, s), SAFFRON)
    d = ImageDraw.Draw(img)
    d.ellipse((s * 0.04, s * 0.04, s * 0.96, s * 0.96), outline=NAVY, width=int(s * 0.016))     # ring
    depth = int(s * 0.04)
    stem = (s * 0.395, s * 0.40, s * 0.605, s * 0.86)
    for i in range(depth, 0, -1):                                                              # hard extruded shadow
        d.rounded_rectangle((stem[0] + i, stem[1] + i, stem[2] + i, stem[3] + i), radius=int(s * 0.07), fill=NAVY)
    d.rounded_rectangle(stem, radius=int(s * 0.07), fill=CREAM)
    star(img, int(s * 0.5) + depth, int(s * 0.24) + depth, int(s * 0.14), NAVY, outline=NAVY, angle=0)
    star(img, int(s * 0.5), int(s * 0.24), int(s * 0.14), CREAM, outline=NAVY, angle=0)
    star(img, int(s * 0.25), int(s * 0.34), int(s * 0.05), CREAM, outline=NAVY, angle=-10)
    star(img, int(s * 0.76), int(s * 0.62), int(s * 0.045), CREAM, outline=NAVY, angle=20)
    star(img, int(s * 0.30), int(s * 0.74), int(s * 0.035), NAVY, outline=NAVY, angle=8)
    return img


def logo_circle(img: Image.Image, size: int, x1: int, y0: int, ring: str = NAVY) -> None:
    if not PROFILE.exists():
        make_logo().save(PROFILE)
    logo = Image.open(PROFILE).convert("RGB").resize((size, size), Image.LANCZOS)
    m = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    m = m.resize((size, size), Image.LANCZOS)
    x0, r = x1 - size, 5
    ImageDraw.Draw(img).ellipse((x0 - r, y0 - r, x1 + r, y0 + size + r), fill=ring)
    img.paste(logo, (x0, y0), m)


# ----------------------------------------------------------------------------- headline
def _clean(w: str) -> str:
    return re.sub(r"[^\w]", "", w).upper()


def _wrap(words: list[str], f_base: ImageFont.FreeTypeFont, max_w: int, max_lines: int,
          max_h: int = 720) -> list[list[str]]:
    """Split into the number of balanced lines that gives the BIGGEST letters while still fitting max_h."""
    probe = font("chunk", 100)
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
                  seed: int = 0) -> int:
    """Poster headline: every line sized to fill the width, tilted a little, highlighted words recoloured.
    Returns the y of the bottom of the block."""
    words = text.upper().split()
    hl = {_clean(h) for h in highlights}
    base = font("chunk", 200)
    lines = _wrap(words, base, W - 150, 5, max_h)
    rng = random.Random(seed)
    layers, total = [], 0
    for line in lines:
        # size this line so it spans ~the full width (clamped so lines stay varied but readable)
        probe = font("chunk", 100)
        wlen = probe.getlength(" ".join(line))
        size = max(70, min(220, 100 * (W - 170) / wlen))
        f = font("chunk", size)
        depth = max(5, int(size * 0.055))
        parts, x = [], 0
        for w in line:
            is_hl = _clean(w) in hl
            lay = _text_layer(w, f, th["hl"] if is_hl else th["text"],
                              th["hl_shadow"] if is_hl else th["shadow"], depth)
            parts.append((lay, x))
            x += lay.width + int(size * 0.18) - 2 * (depth + 8)
        row = Image.new("RGBA", (x + 20, max(p.height for p, _ in parts)), (0, 0, 0, 0))
        for lay, px in parts:
            row.alpha_composite(lay, (px, (row.height - lay.height) // 2))
        layers.append((row, size))
        total += int(size * 1.0)
    scale = min(1.0, max_h / max(total, 1))
    y = top
    angles = [-1.8, 1.4, -1.2, 1.8, -1.4]
    for i, (row, size) in enumerate(layers):
        if scale < 1:
            row = row.resize((int(row.width * scale), int(row.height * scale)), Image.LANCZOS)
        h = int(size * 1.0 * scale)
        _paste_rot(img, row, W / 2 + rng.randint(-8, 8), y + h / 2, angles[(i + seed) % len(angles)])
        y += h
    return y


def kicker(img: Image.Image, text: str, th: dict, x: int, y: int) -> None:
    d = ImageDraw.Draw(img)
    f = font("chunk", 38)
    w = f.getlength(text.upper()) + 56
    d.rounded_rectangle((x, y, x + w, y + 66), radius=33, fill=th["small"])
    d.text((x + w / 2, y + 35), text.upper(), font=f, fill=th["bg"], anchor="mm")


def burst(img: Image.Image, cx: int, cy: int, r: int, th: dict, text: str, angle: float = -8) -> None:
    """Starburst sticker with a big number (like the 'DUTY-FREE 100%' slide in the references)."""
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
    d.text((r * 1.1, r * 1.1), text, font=f, fill=th["bg"] if th["bg"] != th["hl"] else WHITE, anchor="mm")
    _paste_rot(img, lay, cx, cy, angle)


def explanation_note(img: Image.Image, th: dict, cx: int, cy: int, text: str = "Explanation below",
                     size: int = 46) -> None:
    """Handwritten note with the pointing-down emoji ('\\n' in text = line break)."""
    f = font("hand", size)
    emoji = ASSETS_DIR / "emoji_point_down.png"
    rows = text.split("\n")
    lh = int(size * 1.25)
    width = int(max(f.getlength(r) for r in rows)) + size + 40
    lay = Image.new("RGBA", (width, lh * len(rows) + 20), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    for i, r in enumerate(rows):
        d.text((0, lh * i + lh // 2 + 8), r, font=f, fill=th["small"], anchor="lm")
    if emoji.exists():
        e = Image.open(emoji).convert("RGBA").resize((size, size), Image.LANCZOS)
        lay.alpha_composite(e, (int(f.getlength(rows[-1])) + 14, lh * (len(rows) - 1) + 8))
    _paste_rot(img, lay, cx, cy, -4)


# ----------------------------------------------------------------------------- post types
def render_pop_single(post: dict, main_photo: Image.Image | None, out: Path, theme: str = "saffron") -> Path:
    th = THEMES[theme]
    img = Image.new("RGB", (W, H), th["bg"])
    seed = int(hashlib.md5(post["image_hook"].encode()).hexdigest()[:6], 16)
    rng = random.Random(seed)

    # --- picture (bottom): cut-out person, else tilted sticker photo
    side = rng.choice(["left", "right"])
    pic_top = 760
    cut = cutout(main_photo) if main_photo is not None else None
    if cut is not None:
        ph = 700
        sc = ph / cut.height
        if cut.width * sc > 680:
            sc = 680 / cut.width
        cut = cut.resize((int(cut.width * sc), int(cut.height * sc)), Image.LANCZOS)
        st = _sticker_outline(cut, border=14)
        x = 30 if side == "left" else W - st.width - 30
        img.paste(st, (x, H - st.height + 60), st)                    # cropped by the bottom edge, like the references
        pic_box = (x, H - st.height + 60, x + st.width, H)
    elif main_photo is not None:
        st = _sticker_photo(main_photo, 880, 500).rotate(rng.choice([-3, 2.5]), expand=True, resample=Image.BICUBIC)
        x = (W - st.width) // 2
        y = H - st.height - 95
        img.paste(st, (x, y), st)
        pic_box = (x, y, x + st.width, y + st.height)
    else:
        pic_box = (0, H, 0, H)

    # --- headline block
    bottom = draw_headline(img, post["image_hook"], post.get("highlight_words", []), th, top=180, max_h=560, seed=seed)

    # --- doodles (never over the headline text: edges + near the picture)
    star(img, 70 if side == "right" else W - 70, 700, 34, th["star"], angle=rng.randint(-20, 20))
    star(img, W - 80 if side == "right" else 90, 1290, 28, th["star"], angle=rng.randint(-20, 20))
    star(img, pic_box[2] - 40 if side == "left" else pic_box[0] + 40, max(bottom + 30, pic_box[1] - 20), 30,
         th["star"], angle=rng.randint(-20, 20))

    # --- chrome: kicker, logo, explanation note
    kicker(img, post.get("category") or "news", th, 44, 60)
    logo_circle(img, 118, W - 40, 40, ring=th["small"])
    note_x = (W - 330) if side == "left" else 330
    num = re.search(r"\d[\d.,]*\s?%?", post["image_hook"])
    big_note = False
    if cut is None:
        note_x = W // 2
    elif not num:
        big_note = True
    elif num:                                           # big-number burst on the empty side of the cut-out
        bx = (W - 290) if side == "left" else 290
        burst(img, bx, 980, 215, th, num.group(0).strip().rstrip(".,"))
    if big_note:                                        # fill the empty side beside the cut-out
        sx = (W - 300) if side == "left" else 270
        explanation_note(img, th, sx, 1010, "Explanation\nbelow", size=64)
        squiggle(img, sx - 150, 1130, 300, th["line"], amp=10)
    else:
        explanation_note(img, th, note_x, H - 70)
        squiggle(img, note_x - 140, H - 28, 280, th["line"])
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=94)
    return out


def render_pop_slide(post: dict, slide: dict, n: int, total: int, out: Path, theme: str = "cream") -> Path:
    """Explanation slide: label chip, big tilted title, short body in a friendly hand font, page counter."""
    th = THEMES[theme]
    img = Image.new("RGB", (W, H), th["bg"])
    seed = n * 7
    kicker(img, slide["label"], th, 60, 70)
    logo_circle(img, 104, W - 40, 50, ring=th["small"])
    hl = [w for w in slide["title"].split() if re.search(r"\d", w)] or slide["title"].split()[-1:]
    bottom = draw_headline(img, slide["title"], hl, th, top=210, max_h=520, seed=seed)
    # body
    f = None
    for size in range(54, 32, -2):
        f = font("hand", size)
        words, lines, cur = slide["text"].split(), [], ""
        for w in words:
            t = f"{cur} {w}".strip()
            if f.getlength(t) > W - 170 and cur:
                lines.append(cur)
                cur = w
            else:
                cur = t
        lines.append(cur)
        if len(lines) * size * 1.4 <= H - bottom - 250:
            break
    d = ImageDraw.Draw(img)
    y = max(bottom + 50, 780)
    for line in lines:
        d.text((W / 2, y), line, font=f, fill=th["small"], anchor="ma")
        y += int(f.size * 1.4)
    star(img, 90, 780, 30, th["star"], angle=-12)
    star(img, W - 90, H - 200, 36, th["star"], angle=14)
    d.text((60, H - 80), f"{n}/{total}", font=font("chunk", 40), fill=th["small"], anchor="ls")
    explanation_note(img, th, W - 300, H - 90, "Swipe") if n < total else explanation_note(img, th, W - 330, H - 90)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=94)
    return out
