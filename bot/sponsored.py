"""M10 — Local & sponsored posts (earning), with YOUR approval for every post.

Flow:
  1. intake   : shop owners fill a Google Form -> responses sheet -> a "public" tab (no phone/email)
                published as CSV -> SPONSOR_SHEET_CSV secret
  2. draft    : for each new row, AI writes a caption from the form ONLY (no invented claims),
                renders the saffron post with a "PAID PARTNERSHIP" or "LOCAL FIND" pill
  3. approve  : the draft is opened as a GitHub Issue with preview images + caption.
                Add label  approved  -> it posts in the next single-post slot (max 1 per day)
                Add label  rejected  -> it is dropped
  4. publish  : caption starts with the disclosure; the issue gets the Instagram link and is closed
  5. records  : data/sponsored.json keeps every request, decision and post (for invoices / tax)

Run locally:  .venv\\Scripts\\python -m bot.sponsored test     (drafts a sample shop, no issue, no post)
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from bot.ai import AIError, ask_json
from bot.config import CFG, DATA_DIR, OUTPUT_DIR, secret
from bot.photos import Photo, _download

TZ = ZoneInfo(CFG["schedule"]["timezone"])
STORE = DATA_DIR / "sponsored.json"
SP = CFG.get("sponsored", {})
MAX_PER_DAY = SP.get("max_per_day", 1)
MAX_DRAFTS_PER_RUN = 2
LABELS = {"approved": "2ea44f", "rejected": "d73a4a", "sponsored-draft": "FF9933"}


# ===================================================================== storage
def load() -> list[dict]:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save(items: list[dict]) -> None:
    STORE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


# ===================================================================== 1. intake
FIELDS = {                      # our field -> words to look for in the form's question titles
    "timestamp": ["timestamp"], "shop": ["shop", "business", "brand", "event name", "name of"],
    "category": ["what is it", "sell", "category"],
    "area": ["area", "locality"], "city": ["city"], "address": ["address"], "maps": ["maps"],
    "special": ["special"], "offer": ["price", "offer"], "opening": ["opening date", "opened"],
    "timings": ["timing", "hours"], "instagram": ["instagram"], "photos": ["photo link", "photos"],
    "consent": ["own these photos", "allow"], "type": ["request type", "type of"],
}


def _map_headers(headers: list[str]) -> dict[str, int]:
    out = {}
    for i, h in enumerate(headers):
        hl = h.lower()
        for key, words in FIELDS.items():
            if key not in out and any(w in hl for w in words):
                out[key] = i
                break
    return out


def read_requests(source: str | None = None) -> list[dict]:
    """Rows from the published CSV (or a local CSV file for tests)."""
    source = source or secret("SPONSOR_SHEET_CSV", required=False)
    if not source:
        return []
    if source.startswith("http"):
        r = requests.get(source, timeout=30)
        if r.status_code != 200:
            print(f"  sponsored: could not read the form sheet (HTTP {r.status_code})")
            return []
        text = r.content.decode("utf-8-sig")
    else:
        text = Path(source).read_text(encoding="utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 2:
        return []
    cols = _map_headers(rows[0])
    out = []
    for raw in rows[1:]:
        row = {k: (raw[i].strip() if i < len(raw) else "") for k, i in cols.items()}
        if not row.get("shop") or not row.get("special"):
            continue
        row["paid"] = "free" not in row.get("type", "paid").lower()
        row["id"] = hashlib.sha1(f"{row.get('timestamp')}|{row['shop']}".encode()).hexdigest()[:10]
        out.append(row)
    return out


# ===================================================================== photos from links
def _direct_link(url: str) -> str:
    m = re.search(r"drive\.google\.com/(?:file/d/|open\?id=|uc\?id=)([\w-]+)", url)
    if m:
        return f"https://drive.google.com/uc?export=download&id={m.group(1)}"
    return url


def shop_photos(row: dict) -> list[Photo]:
    photos = []
    for link in re.split(r"[\s,]+", row.get("photos", "")):
        if not link:
            continue
        if Path(link).exists():                                    # local file (tests)
            photos.append(Photo(Path(link), "", link))
            continue
        if link.startswith("http"):
            p = _download(_direct_link(link), require_photo=False)
            if p:
                photos.append(Photo(p, "", link))
        if len(photos) >= 4:
            break
    return photos


# ===================================================================== 2. draft
PROMPT = """Write an Instagram post for a PROMOTION on our news page (it may be a shop, restaurant, brand,
product, event, app/website, course or service), using ONLY these details from the requester
(do not add anything that is not here — no "best in city", no health/income claims,
no prices or dates that are not given). If there is no area/city, it is an online or national promotion:

{details}

Post type: {kind}

Return JSON:
{{
  "image_hook": "ALL-CAPS-friendly headline, 8-14 words, curiosity + place, e.g. 'NEW SWEET SHOP IN <AREA> IS SERVING <ITEM> FRESH EVERY MORNING'",
  "highlight_words": ["2-4 words copied exactly from image_hook (area, item, shop name)"],
  "caption": "hook line (max 125 chars, 1 emoji) \\n\\n 2-3 short lines on what is special \\n\\n 📍 area/address line \\n 🕒 timings (if given) \\n 💰 offer/prices (if given) \\n 📲 shop instagram (if given) \\n\\n one question to the audience",
  "hashtags": ["#... 4 local/category hashtags, no spaces"],
  "alt_text": "one sentence describing the photo"
}}"""


def _nums(s: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", s)}


def draft_post(row: dict) -> dict | None:
    kind = "PAID promotion" if row["paid"] else "free 'Local find' feature"
    details = "\n".join(f"- {k}: {v}" for k, v in row.items()
                        if v and k in ("shop", "category", "area", "city", "address", "special", "offer",
                                       "opening", "timings", "instagram"))
    allowed = _nums(details) | {str(i) for i in range(11)}
    feedback = ""
    for _ in range(3):
        try:
            post = ask_json(PROMPT.format(details=details, kind=kind) + feedback, temperature=0.6)
        except AIError:
            return None
        bad = (_nums(post.get("image_hook", "")) | _nums(post.get("caption", ""))) - allowed
        if not bad and post.get("image_hook") and post.get("caption"):
            break
        feedback = f"\n\nFIX: these numbers are not in the details: {', '.join(sorted(bad))}. Use only given facts."
    else:
        return None
    shop = row["shop"]
    disclosure = f"Paid partnership with {shop} #ad" if row["paid"] else "Local find 🧡 (not a paid post)"
    tags = [t if t.startswith("#") else f"#{t}" for t in post.get("hashtags", [])][:4]
    tags = (["#ad"] if row["paid"] else []) + [t for t in tags if t.lower() != "#ad"]
    handle = secret("IG_HANDLE", required=False) or ""
    post["final_caption"] = "\n\n".join([
        disclosure, post["caption"].strip(),
        f"Want your shop featured? DM {handle} or email us (link in bio).", " ".join(tags[:5])])[:2200]
    post["highlight_words"] = [w for h in post.get("highlight_words", []) for w in str(h).split()][:5]
    post["pill"] = "PAID PARTNERSHIP" if row["paid"] else "LOCAL FIND"
    post["category"] = f"{row.get('category') or 'local'} · {row.get('area') or row.get('city') or ''}".strip(" ·")
    place = row.get("area") or row.get("city")
    post["headline"] = f"{shop} — {place}" if place else shop
    post["keywords"] = [shop.lower()]
    return post


def render_draft(row: dict, post: dict, out_dir: Path) -> list[Path] | None:
    from bot.render import render_single
    photos = shop_photos(row)
    if not photos:
        return None
    images = [render_single(post, {"main": photos[0], "insets": photos[1:2]}, out_dir / "01_post.jpg",
                            footer="Details below 👇", label=post["category"])]
    return images


# ===================================================================== 3. GitHub issue approval
def _gh():
    repo = secret("GITHUB_REPO")
    return (f"https://api.github.com/repos/{repo}",
            {"Authorization": f"Bearer {secret('GITHUB_TOKEN')}", "Accept": "application/vnd.github+json"})


def _ensure_labels():
    base, h = _gh()
    for name, color in LABELS.items():
        requests.post(f"{base}/labels", headers=h, json={"name": name, "color": color}, timeout=30)


def open_issue(item: dict, image_urls: list[str]) -> int:
    base, h = _gh()
    _ensure_labels()
    row, post = item["row"], item["post"]
    body = "\n".join([
        f"### {'💰 PAID' if row['paid'] else '🧡 FREE local find'} — {row['shop']} ({row.get('area')}, {row.get('city')})",
        "", *[f"![preview]({u})" for u in image_urls], "",
        "**Caption that will be posted:**", "```", post["final_caption"], "```", "",
        f"Offer: {row.get('offer') or '—'} · Timings: {row.get('timings') or '—'} · Maps: {row.get('maps') or '—'}",
        "", "---",
        "✅ To post: add the label **approved** (posts in the next single-post slot, max "
        f"{MAX_PER_DAY}/day).  ❌ To drop: add the label **rejected**.",
        "_Contact details stay in your private Google Sheet — they are never shown here._",
    ])
    r = requests.post(f"{base}/issues", headers=h, timeout=30, json={
        "title": f"[Sponsored draft] {item['post']['headline']}",
        "body": body, "labels": ["sponsored-draft"]})
    r.raise_for_status()
    return r.json()["number"]


def issue_state(number: int) -> str:
    base, h = _gh()
    r = requests.get(f"{base}/issues/{number}", headers=h, timeout=30).json()
    names = {l["name"] for l in r.get("labels", [])}
    return "approved" if "approved" in names else "rejected" if "rejected" in names else \
        "closed" if r.get("state") == "closed" else "waiting"


def close_issue(number: int, comment: str) -> None:
    base, h = _gh()
    requests.post(f"{base}/issues/{number}/comments", headers=h, json={"body": comment}, timeout=30)
    requests.patch(f"{base}/issues/{number}", headers=h, json={"state": "closed"}, timeout=30)


# ===================================================================== called by the scheduler
def sync(dry_run: bool = False) -> None:
    """Every run: turn new form rows into draft issues; pick up approvals/rejections."""
    if not SP.get("enabled", False):
        return
    from bot.publish import host_images
    items = load()
    known = {i["id"] for i in items}
    made = 0
    for row in read_requests():
        if row["id"] in known or made >= MAX_DRAFTS_PER_RUN:
            continue
        item = {"id": row["id"], "row": row, "status": "skipped", "created_at": time.time()}
        if not row.get("consent"):
            item["reason"] = "owner did not confirm photo rights"
        else:
            post = draft_post(row)
            stamp = datetime.now(TZ).strftime("%Y%m%d")
            images = render_draft(row, post, OUTPUT_DIR / "sponsored" / row["id"]) if post else None
            if not post or not images:
                item["reason"] = "could not draft (no usable photos or caption failed checks)"
            elif dry_run:
                item.update(status="practice", post=post)
            else:
                urls = host_images(images, f"{stamp}-draft-{row['id']}")
                item.update(status="waiting", post=post, issue=open_issue({**item, "post": post}, urls))
            made += 1
        print(f"  sponsored: {row['shop']} -> {item['status']} {item.get('reason', '')}")
        if not dry_run:
            items.append(item)
    if not dry_run:
        for it in items:
            if it["status"] == "waiting":
                st = issue_state(it["issue"])
                if st in ("approved", "rejected"):
                    it["status"] = st
                    if st == "rejected":
                        close_issue(it["issue"], "Dropped ❌ — this will not be posted.")
                elif st == "closed":
                    it["status"] = "rejected"
        save(items)


def posted_today(items: list[dict]) -> int:
    today = datetime.now(TZ).date()
    return sum(1 for i in items if i.get("status") == "posted"
               and datetime.fromtimestamp(i.get("posted_at", 0), TZ).date() == today)


def next_approved() -> dict | None:
    if not SP.get("enabled", False):
        return None
    items = load()
    if posted_today(items) >= MAX_PER_DAY:
        return None
    ready = [i for i in items if i["status"] == "approved"]
    return min(ready, key=lambda i: i["created_at"]) if ready else None


def build_for_posting(item: dict) -> tuple[list[Path], str, dict] | None:
    out = OUTPUT_DIR / "runs" / f"{datetime.now(TZ).strftime('%Y%m%d-%H%M')}-sponsored"
    images = render_draft(item["row"], item["post"], out)
    if not images:
        return None
    meta = {**item["post"], "post_type": "sponsored", "is_breaking": False}
    return images, item["post"]["final_caption"], meta


def mark_posted(item_id: str, permalink: str) -> None:
    items = load()
    for it in items:
        if it["id"] == item_id:
            it.update(status="posted", posted_at=time.time(), permalink=permalink)
            close_issue(it["issue"], f"Posted ✅ {permalink}\n\nRemember to switch on Instagram's "
                                     "*Paid partnership* label for paid posts (Edit post → Advanced settings).")
    save(items)


# ===================================================================== local test
if __name__ == "__main__":
    import sys
    from bot.photos import find_photo
    sys.stdout.reconfigure(encoding="utf-8")
    pic = None
    for q, k in (("jalebi", "subject"), ("Kaju katli", "subject"), ("Indian sweets", "scene"), ("sweet shop", "scene")):
        pic = find_photo(q, k)
        if pic:
            break
    sample = OUTPUT_DIR / "sponsor_sample.csv"
    sample.write_text(
        "Timestamp,Shop / business name,What do you sell?,Area / locality,City,Full address,Google Maps link,"
        "What's special?,Prices / offer,Opening date,Timings,Shop Instagram handle,Photo links,"
        "I own these photos and allow All Info For All to use them,Request type\n"
        f'2026-12-01 10:00,Sri Laxmi Sweets,Sweets & snacks,Kukatpally,Hyderabad,"Road No 3, KPHB Colony",,'
        f'"Pure ghee sweets made fresh every morning; famous for kaju katli and hot jalebi from 5 pm",'
        f'"Kaju katli Rs 900/kg, 10% opening offer till 15 Dec",2026-12-01,9 am - 10 pm,@srilaxmisweets_test,'
        f'{pic.path.relative_to(Path.cwd()).as_posix() if pic else ""},Yes,Paid promotion\n', encoding="utf-8")
    row = read_requests(str(sample))[0]
    post = draft_post(row)
    if not post:
        raise SystemExit("draft failed")
    imgs = render_draft(row, post, OUTPUT_DIR / "sponsored" / "sample")
    print("IMAGE HOOK:", post["image_hook"], post.get("highlight_words"))
    print("IMAGE:", imgs[0] if imgs else None)
    print("CAPTION:\n" + post["final_caption"])
