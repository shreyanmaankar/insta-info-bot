"""M5 — Post image renderer: photo + bold caps headline, saffron (#FF9933) highlights.

Three post types (1080 x 1350 each):
  single     : photo, optional circle inset, label, ALL-CAPS headline, "Explanation below 👇"
  roundup    : cover collage "WHAT JUST HAPPENED ... LAST 24 HOURS?" + one photo slide per story
  deep dive  : hook cover + 4 explanation slides (what happened / key numbers / why it matters / what's next)

Run:  .venv\\Scripts\\python -m bot.render      (renders samples from data/latest_posts.json into output/)
"""
from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from bot.config import ASSETS_DIR, CFG, OUTPUT_DIR
from bot.photos import Photo, photos_for_post

B = CFG["brand"]
W, H = B["image_size"]
FONTS = ASSETS_DIR / "fonts"
EMOJI = ASSETS_DIR / "emoji_point_down.png"


def _rgb(h: str) -> tuple:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


SAFFRON = _rgb(B["colors"]["saffron"])     # the ONE brand colour
BLACK = _rgb(B["colors"]["black"])
WHITE = _rgb(B["colors"]["white"])
SIDE = 44                                  # side margin for headlines


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    files = {"head": "BebasNeue-Regular", "anton": "Anton-Regular", "body": "Poppins-SemiBold",
             "bodybold": "Poppins-ExtraBold", "small": "Poppins-Medium"}
    return ImageFont.truetype(str(FONTS / f"{files[name]}.ttf"), size)


# ===================================================================== backgrounds
def cover_crop(img: Image.Image, w: int, h: int, focus_y: float = 0.3) -> Image.Image:
    scale = max(w / img.width, h / img.height)
    img = img.resize((max(w, round(img.width * scale)), max(h, round(img.height * scale))), Image.LANCZOS)
    left = (img.width - w) // 2
    top = int((img.height - h) * focus_y)
    return img.crop((left, top, left + w, top + h))


def base_canvas(photo: Photo | None) -> Image.Image:
    if photo:
        return cover_crop(photo.open(), W, H)
    # no free photo found: dark canvas with saffron stripes (still on-brand)
    img = Image.new("RGB", (W, H), BLACK)
    d = ImageDraw.Draw(img)
    for i in range(-H, W, 90):
        d.line([(i, 0), (i + H, H)], fill=(40, 26, 12), width=30)
    d.ellipse((W - 520, -260, W + 260, 520), outline=SAFFRON, width=14)
    return img


def shade_bottom(img: Image.Image, start: float = 0.40, solid: float = 0.70) -> None:
    """Black fade over the lower part so white text is always readable."""
    mask = Image.new("L", (1, H), 0)
    y0, y1 = int(H * start), int(H * solid)
    for y in range(H):
        t = 0 if y < y0 else 1 if y >= y1 else (y - y0) / (y1 - y0)
        mask.putpixel((0, y), int(255 * (t * t * (3 - 2 * t))))       # smoothstep
    img.paste(Image.new("RGB", (W, H), BLACK), (0, 0), mask.resize((W, H)))


# ===================================================================== text pieces
def _clean(w: str) -> str:
    return re.sub(r"[^\w%₹$¥€]", "", w.lower())


def fit_headline(text: str, max_w: int, max_h: int, max_lines: int = 5):
    words = text.upper().replace("'", "’").split()
    for size in range(170, 60, -3):
        f = font("head", size)
        space = f.getlength(" ") * 0.9
        lines, cur, cur_w = [], [], 0.0
        ok = True
        for w in words:
            ww = f.getlength(w)
            if ww > max_w:
                ok = False
                break
            add = ww if not cur else cur_w + space + ww
            if cur and add > max_w:
                lines.append(cur)
                cur, cur_w = [w], ww
            else:
                cur.append(w)
                cur_w = add
        if cur:
            lines.append(cur)
        line_h = int(size * 0.98)
        if ok and len(lines) <= max_lines and line_h * len(lines) <= max_h:
            return f, lines, line_h, space
    f = font("head", 60)
    return f, [words], 60, f.getlength(" ")


def draw_headline(img: Image.Image, text: str, highlights: list[str], bottom: int, max_h: int) -> int:
    """Centered ALL-CAPS headline whose last line ends at `bottom`. Returns the top y."""
    d = ImageDraw.Draw(img)
    hl = {_clean(h) for h in highlights or []}
    f, lines, line_h, space = fit_headline(text, W - 2 * SIDE, max_h)
    top = bottom - line_h * len(lines)
    y = top
    for line in lines:
        widths = [f.getlength(w) for w in line]
        x = (W - (sum(widths) + space * (len(line) - 1))) / 2
        for w, ww in zip(line, widths):
            d.text((x + 3, y + line_h + 3), w, font=f, fill=(0, 0, 0), anchor="ls")      # soft shadow
            d.text((x, y + line_h), w, font=f, fill=SAFFRON if _clean(w) in hl else WHITE, anchor="ls")
            x += ww + space
        y += line_h
    return top


def draw_label(img: Image.Image, text: str, y: int) -> None:
    """—————  LABEL  ————— centred line above the headline (like the reference pages)."""
    d = ImageDraw.Draw(img)
    f = font("anton", 30)
    text = text.upper()
    tw = f.getlength(text)
    cx = W / 2
    d.text((cx, y), text, font=f, fill=WHITE, anchor="mm")
    d.line([(SIDE + 60, y), (cx - tw / 2 - 22, y)], fill=WHITE, width=2)
    d.line([(cx + tw / 2 + 22, y), (W - SIDE - 60, y)], fill=WHITE, width=2)


PROFILE = ASSETS_DIR / "profile.png"
LOGO_SIZE = 116


def draw_watermark(img: Image.Image) -> None:
    """The profile picture, as a circle, top-right (falls back to the brand name if missing)."""
    x1, y0 = W - 34, 34
    if not PROFILE.exists():
        ImageDraw.Draw(img).text((x1, y0 + 6), B["name"].upper(), font=font("anton", 26), fill=WHITE, anchor="ra")
        return
    s = LOGO_SIZE
    logo = Image.open(PROFILE).convert("RGB").resize((s, s), Image.LANCZOS)
    mask = Image.new("L", (s * 4, s * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, s * 4 - 1, s * 4 - 1), fill=255)
    mask = mask.resize((s, s), Image.LANCZOS)
    x0 = x1 - s
    ring = 4
    ImageDraw.Draw(img).ellipse((x0 - ring, y0 - ring, x1 + ring, y0 + s + ring), fill=WHITE)   # thin white ring
    img.paste(logo, (x0, y0), mask)


def draw_pill(img: Image.Image, text: str, x: int, y: int, size: int = 30) -> None:
    d = ImageDraw.Draw(img)
    f = font("anton", size)
    tw = f.getlength(text)
    h = size + 26
    d.rounded_rectangle((x, y, x + tw + 48, y + h), radius=h // 2, fill=SAFFRON)
    d.text((x + 24, y + h / 2), text, font=f, fill=BLACK, anchor="lm")


def draw_footer(img: Image.Image, text: str, with_emoji: bool = True) -> None:
    d = ImageDraw.Draw(img)
    f = font("body", 30)
    arrow = "→" in text
    text = text.replace("👇", "").replace("→", "").strip()
    em = 38 if with_emoji else 0
    af = font("anton", 34)
    arrow_w = (af.getlength("→") + 12) if arrow else 0
    total = f.getlength(text) + (12 + em if em else 0) + arrow_w
    x, cy = (W - total) / 2, H - 42
    d.text((x, cy), text, font=f, fill=WHITE, anchor="lm")
    if arrow:
        d.text((x + f.getlength(text) + 12, cy), "→", font=af, fill=SAFFRON, anchor="lm")
    if em and EMOJI.exists():
        e = Image.open(EMOJI).convert("RGBA").resize((em, em), Image.LANCZOS)
        img.paste(e, (int(x + f.getlength(text) + 12), int(cy - em / 2)), e)


def draw_inset(img: Image.Image, photo: Photo, cx: int, cy: int, dia: int) -> None:
    """Circle photo with a saffron ring (like the circular insets on the reference pages)."""
    ring = 10
    pic = cover_crop(photo.open(), dia, dia, focus_y=0.25)
    mask = Image.new("L", (dia * 4, dia * 4), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, dia * 4 - 1, dia * 4 - 1), fill=255)
    mask = mask.resize((dia, dia), Image.LANCZOS)
    d = ImageDraw.Draw(img)
    d.ellipse((cx - dia // 2 - ring, cy - dia // 2 - ring, cx + dia // 2 + ring, cy + dia // 2 + ring), fill=SAFFRON)
    img.paste(pic, (cx - dia // 2, cy - dia // 2), mask)


def _wrap_body(text: str, f: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        trial = f"{cur} {w}".strip()
        if f.getlength(trial) > max_w and cur:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    return lines + ([cur] if cur else [])


# ===================================================================== post types
HEAD_BOTTOM = H - 96          # headline baseline area ends here (footer below)
HEAD_MAX_H = 470


def render_single(post: dict, photos: dict, out: Path, footer: str | None = None,
                  label: str | None = None) -> Path:
    img = base_canvas(photos.get("main"))
    shade_bottom(img)
    if photos.get("insets"):
        draw_inset(img, photos["insets"][0], W - 220, 330, 300)
    draw_watermark(img)
    if post.get("pill"):                       # e.g. "PAID PARTNERSHIP" / "LOCAL FIND" (M10)
        draw_pill(img, post["pill"], SIDE, 40)
    elif post.get("is_breaking"):
        draw_pill(img, "BREAKING", SIDE, 40)
    top = draw_headline(img, post["image_hook"], post.get("highlight_words", []), HEAD_BOTTOM, HEAD_MAX_H)
    draw_label(img, label or (post.get("category") or "news"), top - 34)
    text = B["footer_text"] if footer is None else footer
    if text:
        draw_footer(img, text, with_emoji="👇" in text)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=93)
    return out


def render_roundup_cover(items: list[tuple[dict, dict]], out: Path) -> Path:
    main = next((ph["main"] for _, ph in items if ph.get("main")), None)
    img = base_canvas(main)
    shade_bottom(img, start=0.42, solid=0.66)
    others = [ph["main"] for _, ph in items[1:] if ph.get("main") and ph["main"] is not main][:3]
    spots = [(W - 230, 250, 330), (W - 165, 545, 230), (W - 420, 560, 200)]   # all clear of the headline
    for p, (cx, cy, dia) in zip(others, spots):
        draw_inset(img, p, cx, cy, dia)
    draw_watermark(img)
    cats = list(dict.fromkeys((p.get("category") or "news").upper() for p, _ in items))[:3]
    sub = "TRENDING IN " + (", ".join(cats[:-1]) + " AND " + cats[-1] if len(cats) > 1 else cats[0])
    d = ImageDraw.Draw(img)
    fs = font("head", 64)
    d.text((W / 2, HEAD_BOTTOM + 10), sub, font=fs, fill=WHITE, anchor="ms")
    top = draw_headline(img, "WHAT JUST HAPPENED AROUND THE WORLD IN THE LAST 24 HOURS?",
                        ["HAPPENED", "WORLD", "LAST", "24", "HOURS?"], HEAD_BOTTOM - 70, 420)
    draw_label(img, "DAILY ROUNDUP", top - 34)
    draw_footer(img, "Swipe for the stories  ·  " + B["footer_text"])
    img.save(out, "JPEG", quality=93)
    return out


def render_explain_slide(post: dict, slide: dict, n: int, total: int, bg: Photo | None, out: Path) -> Path:
    img = base_canvas(bg)
    img = img.filter(ImageFilter.GaussianBlur(14))
    img.paste(Image.new("RGB", (W, H), BLACK), (0, 0), Image.new("L", (W, H), 200))    # dark veil
    d = ImageDraw.Draw(img)
    draw_watermark(img)
    draw_pill(img, slide["label"].upper(), 70, 170, size=34)
    # title
    tf, tlines, tlh, tspace = fit_headline(slide["title"], W - 140, 330, max_lines=3)
    y = 280
    for line in tlines:
        d.text((70, y + tlh), " ".join(line), font=tf, fill=WHITE, anchor="ls")
        y += tlh
    d.rectangle((70, y + 30, 190, y + 38), fill=SAFFRON)
    # body text
    for size in range(54, 30, -2):
        bf = font("body", size)
        blines = _wrap_body(slide["text"], bf, W - 140)
        if len(blines) * size * 1.45 <= H - (y + 90) - 200:
            break
    by = y + 90
    sp = bf.getlength(" ")
    for line in blines:
        x = 70
        for w in line.split():
            d.text((x, by), w, font=bf, fill=SAFFRON if re.search(r"\d", w) else WHITE)   # numbers pop
            x += bf.getlength(w) + sp
        by += int(bf.size * 1.45)
    # page counter + footer
    d.text((70, H - 120), f"{n}/{total}", font=font("anton", 34), fill=SAFFRON, anchor="ls")
    last = n == total
    draw_footer(img, B["footer_text"] if last else "Swipe  →", with_emoji=last)
    img.save(out, "JPEG", quality=93)
    return out


# ===================================================================== public API
def build_post(post: dict, kind: str, out_dir: Path, others: list[dict] | None = None) -> dict:
    """Render all images for a post. kind = single | deep_dive | roundup.
    Returns {"images": [paths], "credits": [photo credits]}."""
    if CFG.get("design") == "pop":                      # new bold look (bot/pop.py); old look kept as fallback
        from bot.pop import build_post_pop
        return build_post_pop(post, kind, out_dir, others)
    out_dir.mkdir(parents=True, exist_ok=True)
    credits: list[str] = []

    def used(ph):
        for p in [ph.get("main")] + ph.get("insets", []):
            if p and p.credit:
                credits.append(p.credit)

    if kind == "roundup":
        items = [(p, photos_for_post(p)) for p in (others or [])]
        for _, ph in items:
            ph["insets"] = []               # story slides: one clean photo each
        images = [render_roundup_cover(items, out_dir / "01_cover.jpg")]
        for i, (p, ph) in enumerate(items, 2):
            used(ph)
            images.append(render_single(p, ph, out_dir / f"{i:02}_story.jpg", footer="",
                                        label=(p.get("category") or "news")))
        return {"images": images, "credits": list(dict.fromkeys(credits))}

    ph = photos_for_post(post)
    used(ph)
    if kind == "single":
        return {"images": [render_single(post, ph, out_dir / "01_post.jpg")], "credits": credits}

    # deep dive
    images = [render_single(post, ph, out_dir / "01_cover.jpg", footer="Swipe to understand  →")]
    slides = post.get("slides", [])[:4]
    bgs = [ph.get("main")] + ph.get("insets", [])
    for i, s in enumerate(slides, 2):
        bg = bgs[(i - 2) % len(bgs)] if any(bgs) else None
        images.append(render_explain_slide(post, s, i, len(slides) + 1, bg, out_dir / f"{i:02}_slide.jpg"))
    return {"images": images, "credits": list(dict.fromkeys(credits))}


if __name__ == "__main__":
    import json
    import sys
    from bot.config import DATA_DIR
    sys.stdout.reconfigure(encoding="utf-8")
    posts = json.loads((DATA_DIR / "latest_posts.json").read_text(encoding="utf-8"))
    root = OUTPUT_DIR / "samples"
    r1 = build_post(posts[0], "single", root / "single")
    r2 = build_post(posts[1 % len(posts)], "deep_dive", root / "deep_dive")
    r3 = build_post(None, "roundup", root / "roundup", others=posts[:5])
    for name, r in (("single", r1), ("deep_dive", r2), ("roundup", r3)):
        print(f"{name}: {len(r['images'])} image(s) -> {r['images'][0].parent}")
        for c in r["credits"]:
            print(f"   📷 {c}")
