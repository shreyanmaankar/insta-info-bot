"""Free-licence photo finder (no copyrighted news photos).

Sources, in order:
  subject (a person, company, place):  Wikipedia lead image (if on Commons) -> Wikimedia Commons search -> Openverse
  scene   (a generic situation):        Pexels (if PEXELS_API_KEY set) -> Openverse -> Wikimedia Commons

Only licences that allow commercial use AND modification (we crop + overlay text):
  CC0, Public Domain, CC BY, CC BY-SA, Pexels licence.   NC / ND / fair-use are rejected.

Every photo comes with a credit line for the caption.
"""
from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass
from html import unescape
from pathlib import Path

import requests
from PIL import Image

from bot.config import OUTPUT_DIR, secret

UA = {"User-Agent": "AllInfoForAllBot/1.0 (educational news explainer; Python requests)"}
CACHE = OUTPUT_DIR / "photos"
MIN_SHORT_SIDE = 640
TIMEOUT = 30


@dataclass
class Photo:
    path: Path
    credit: str            # "Photo: Jane Doe / Wikimedia Commons (CC BY-SA 4.0)" or "" if none needed
    source_url: str

    def open(self) -> Image.Image:
        return Image.open(self.path).convert("RGB")


# ----------------------------------------------------------------- licence rules
def licence_ok(name: str) -> bool:
    n = (name or "").lower().replace("-", " ")
    if not n or "nc" in n.split() or "nd" in n.split() or "non commercial" in n or "noderiv" in n \
            or "fair use" in n or "non free" in n:
        return False
    return any(k in n for k in ("cc0", "public domain", "pd", "cc by", "cc by sa", "by sa", "by", "pexels"))


def _strip_html(s: str) -> str:
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


def looks_like_photo(img: Image.Image) -> bool:
    """Reject maps, charts, diagrams and scanned documents (mostly white / few flat colours)."""
    small = img.convert("RGB").resize((64, 64))
    px = list(small.getdata()) if hasattr(small, "getdata") else []
    white = sum(1 for r, g, b in px if r > 232 and g > 232 and b > 232) / len(px)
    colours = len(set((r // 8, g // 8, b // 8) for r, g, b in px))
    return white < 0.30 and colours > 350


def _download(url: str, require_photo: bool = True) -> Path | None:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".jpg")
    if path.exists():
        return path if (not require_photo or looks_like_photo(Image.open(path))) else None
    try:
        r = requests.get(url, headers=UA, timeout=TIMEOUT)
        if r.status_code != 200:
            return None
        img = Image.open(io.BytesIO(r.content))
        if img.mode in ("RGBA", "LA", "P"):                    # logos with transparency -> white bg
            img = img.convert("RGBA")
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[-1])
            img = bg
        img = img.convert("RGB")
        if require_photo and (min(img.size) < MIN_SHORT_SIDE or not looks_like_photo(img)):
            return None
        img.thumbnail((2000, 2000))
        img.save(path, "JPEG", quality=92)
        return path
    except (requests.RequestException, OSError):
        return None


# ----------------------------------------------------------------- Wikimedia
COMMONS_API = "https://commons.wikimedia.org/w/api.php"


def _commons_info(titles: list[str]) -> list[dict]:
    """imageinfo (url, licence, artist) for Commons file titles."""
    if not titles:
        return []
    r = requests.get(COMMONS_API, params={
        "action": "query", "titles": "|".join(titles[:20]), "prop": "imageinfo",
        "iiprop": "url|extmetadata|size|mime", "iiurlwidth": 1600, "format": "json"}, headers=UA, timeout=TIMEOUT)
    out = []
    for pg in r.json().get("query", {}).get("pages", {}).values():
        if "imageinfo" not in pg:
            continue
        ii = pg["imageinfo"][0]
        md = ii.get("extmetadata", {})
        out.append({
            "title": pg["title"], "url": ii.get("thumburl") or ii["url"], "page": ii.get("descriptionurl", ""),
            "w": ii.get("width", 0), "h": ii.get("height", 0), "mime": ii.get("mime", ""),
            "licence": md.get("LicenseShortName", {}).get("value", ""),
            "artist": _strip_html(md.get("Artist", {}).get("value", "")),
        })
    return out


def _commons_photo(info: dict, allow_logo: bool) -> Photo | None:
    if not licence_ok(info["licence"]):
        return None
    if info["mime"] not in ("image/jpeg",) and not (allow_logo and info["mime"] in ("image/png", "image/svg+xml")):
        return None
    if info["mime"] == "image/jpeg" and min(info["w"], info["h"]) < MIN_SHORT_SIDE:
        return None
    path = _download(info["url"], require_photo=not allow_logo)
    if not path:
        return None
    artist = info["artist"][:60] or "Unknown"
    lic = info["licence"]
    credit = "" if lic.lower().startswith(("public domain", "pd")) else f"{artist} / Wikimedia Commons ({lic})"
    return Photo(path, credit, info["page"])


def wikipedia_lead_image(subject: str, allow_logo: bool = False) -> Photo | None:
    """The main photo on the subject's Wikipedia page — best for people, companies, places."""
    r = requests.get("https://en.wikipedia.org/w/api.php", params={
        "action": "query", "generator": "search", "gsrsearch": subject, "gsrlimit": 1,
        "prop": "pageimages", "piprop": "name", "format": "json"}, headers=UA, timeout=TIMEOUT)
    pages = list(r.json().get("query", {}).get("pages", {}).values())
    if not pages or "pageimage" not in pages[0]:
        return None
    info = _commons_info([f"File:{pages[0]['pageimage']}"])  # non-free (fair-use) files are not on Commons
    return _commons_photo(info[0], allow_logo) if info else None


def commons_search(query: str, allow_logo: bool = False) -> Photo | None:
    r = requests.get(COMMONS_API, params={
        "action": "query", "list": "search", "srsearch": f"{query} filetype:bitmap", "srnamespace": 6,
        "srlimit": 10, "format": "json"}, headers=UA, timeout=TIMEOUT)
    titles = [s["title"] for s in r.json().get("query", {}).get("search", [])]
    infos = _commons_info(titles)
    infos.sort(key=lambda i: titles.index(i["title"]) if i["title"] in titles else 99)
    for info in infos:
        p = _commons_photo(info, allow_logo)
        if p:
            return p
    return None


# ----------------------------------------------------------------- Openverse
def openverse_search(query: str) -> Photo | None:
    r = requests.get("https://api.openverse.org/v1/images/", params={
        "q": query, "license_type": "commercial,modification", "page_size": 10, "size": "large",
        "mature": "false"}, headers=UA, timeout=TIMEOUT)
    if r.status_code != 200:
        return None
    for x in r.json().get("results", []):
        lic = f"CC {x['license'].upper()} {x.get('license_version', '')}".strip()
        if x["license"] in ("cc0", "pdm"):
            lic = "Public domain"
        if not licence_ok(lic) or min(x.get("width") or 0, x.get("height") or 0) < MIN_SHORT_SIDE:
            continue
        path = _download(x["url"])
        if path:
            credit = "" if lic == "Public domain" else f"{(x.get('creator') or 'Unknown')[:60]} / {x['source']} ({lic})"
            return Photo(path, credit, x.get("foreign_landing_url", x["url"]))
    return None


# ----------------------------------------------------------------- Pexels (optional free key)
def pexels_search(query: str) -> Photo | None:
    key = secret("PEXELS_API_KEY", required=False)
    if not key:
        return None
    r = requests.get("https://api.pexels.com/v1/search", params={"query": query, "orientation": "portrait",
                                                                 "per_page": 5},
                     headers={"Authorization": key}, timeout=TIMEOUT)
    if r.status_code != 200:
        return None
    for p in r.json().get("photos", []):
        path = _download(p["src"]["large2x"])
        if path:
            return Photo(path, "", p["url"])            # Pexels licence: no credit required
    return None


# ----------------------------------------------------------------- public API
_found: dict[tuple, Photo | None] = {}


def find_photo(query: str, kind: str = "subject", allow_logo: bool = False) -> Photo | None:
    """Cached per run, so the same story always gets the same photo (cover, slides, roundup)."""
    if not query:
        return None
    key = (query.lower().strip(), kind, allow_logo)
    if key not in _found or _found[key] is None:
        _found[key] = _find_photo(query, kind, allow_logo)
    return _found[key]


def _find_photo(query: str, kind: str, allow_logo: bool) -> Photo | None:
    if kind == "subject":
        order = [lambda: wikipedia_lead_image(query, allow_logo), lambda: commons_search(query, allow_logo),
                 lambda: openverse_search(query)]
    else:
        order = [lambda: pexels_search(query), lambda: openverse_search(query), lambda: commons_search(query)]
    for fn in order:
        try:
            p = fn()
            if p:
                return p
        except (requests.RequestException, ValueError, KeyError):
            continue
    return None


def photos_for_post(post: dict) -> dict:
    """Main photo + up to 2 inset photos for a post, from the caption writer's photo hints."""
    generic = {"india", "usa", "united states", "china", "world", "europe", "asia", "africa", "america", "uk"}
    subjects = [s for s in post.get("photo_subjects", []) if s and s.strip().lower() not in generic][:3]
    used, found = set(), []
    for s in subjects:
        p = find_photo(s, "subject", allow_logo="logo" in s.lower())
        if p and p.path not in used:
            used.add(p.path)
            found.append(p)
    scene = find_photo(post.get("scene_query", ""), "scene")
    if scene and scene.path in used:
        scene = None
    # Main = first real subject photo (a JPEG photo of a person/place), else the scene
    main = found[0] if found else scene
    insets = [p for p in found[1:]] + ([scene] if scene and main is not scene else [])
    return {"main": main, "insets": insets[:2]}


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    tests = [("Emmanuel Macron", "subject"), ("Reserve Bank of India", "subject"), ("Netflix logo", "subject"),
             ("Lok Sabha", "subject"), ("stock market trading screens", "scene"), ("earthquake damage", "scene")]
    for q, k in tests:
        p = find_photo(q, k, allow_logo="logo" in q)
        print(f"{k:7} {q:32} -> {('✓ ' + p.path.name + '  credit: ' + (p.credit or 'none needed')) if p else '✗ none'}")
