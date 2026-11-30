"""M2 — Trend gatherer.

Pulls free sources, groups reports about the same story, scores each story,
flags breaking news, and drops stories already posted.

Run:  .venv\\Scripts\\python -m bot.trends
"""
from __future__ import annotations

import calendar
import json
import math
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from html import unescape

import feedparser
import requests

from bot.config import CFG, DATA_DIR

TCFG = CFG["trends"]
SRC = TCFG["sources"]
UA = {"User-Agent": "Mozilla/5.0 (InfoBot/1.0; RSS reader)"}
TIMEOUT = 25
HT = "{https://trends.google.com/trending/rss}"

STOPWORDS = set("""
a an the and or but if of to in on at by for with from as is are was were be been being it its this that these
those he she they them his her their we you your our i me my after before over under into out up down off about
than then so not no yes will would can could should may might must has have had do does did new says said say
amid via vs v live update updates today latest news report reports what why how when who where which more most
just also all any some first last per s t one two three year years day days week time big top watch video photos
check here know full list details amp mr ms dr
""".split())

BREAKING_WORDS = {"breaking", "dies", "dead", "killed", "earthquake", "crash", "launch", "launches", "announces",
                  "resigns", "wins", "elected", "attack", "explosion", "verdict", "record", "ban", "banned"}


# ---------------------------------------------------------------- data shapes
@dataclass
class Item:
    title: str
    url: str
    publisher: str
    published: float                      # unix time
    feed: str                             # which source type it came from
    related_publishers: set = field(default_factory=set)
    traffic: int = 0                      # Google Trends approx searches
    points: int = 0                       # Hacker News points
    keywords: set = field(default_factory=set)


@dataclass
class Topic:
    title: str
    keywords: set
    items: list
    publishers: set
    score: float = 0.0
    is_breaking: bool = False
    newest: float = 0.0

    @property
    def age_minutes(self) -> int:
        return int((time.time() - self.newest) / 60)

    @property
    def fingerprint(self) -> list:
        return sorted(self.keywords)[:25]

    def to_dict(self) -> dict:
        return {
            "title": self.title, "score": round(self.score, 1), "is_breaking": self.is_breaking,
            "age_minutes": self.age_minutes, "publishers": sorted(self.publishers),
            "keywords": self.fingerprint,
            "sources": [{"title": i.title, "url": i.url, "publisher": i.publisher, "feed": i.feed}
                        for i in self.items],
        }


# ---------------------------------------------------------------- helpers
def keywords(text: str) -> set:
    text = unescape(text).lower().replace("’", "'")
    words = re.findall(r"[a-z0-9][a-z0-9'.+-]*[a-z0-9+]|[a-z0-9]", text)
    out = set()
    for w in words:
        w = w.replace("'s", "").strip(".'")
        if len(w) < 3 and not w.isdigit():
            continue
        if w in STOPWORDS:
            continue
        if w.endswith("s") and len(w) > 4 and not w.endswith("ss"):
            w = w[:-1]                     # crude plural -> singular
        out.add(w)
    return out


def strip_publisher(title: str) -> tuple[str, str]:
    """'Headline - The Hindu' -> ('Headline', 'The Hindu')"""
    m = re.match(r"^(.*)\s[-–|]\s([^-–|]{2,40})$", title.strip())
    return (m.group(1).strip(), m.group(2).strip()) if m else (title.strip(), "")


def entry_time(e) -> float:
    for key in ("published_parsed", "updated_parsed"):
        if e.get(key):
            return float(calendar.timegm(e[key]))
    return time.time()


def parse_traffic(s: str) -> int:
    m = re.match(r"([\d.,]+)\s*([KkMm]?)", (s or "").replace(",", ""))
    if not m:
        return 0
    n = float(m.group(1))
    return int(n * {"k": 1_000, "m": 1_000_000}.get(m.group(2).lower(), 1))


def get(url: str) -> bytes | None:
    try:
        r = requests.get(url, headers=UA, timeout=TIMEOUT)
        return r.content if r.status_code == 200 else None
    except requests.RequestException:
        return None


# ---------------------------------------------------------------- fetchers
def fetch_google_trends() -> list[Item]:
    raw = get(SRC["google_trends"])
    if not raw:
        return []
    items = []
    for node in ET.fromstring(raw).iter("item"):
        term = node.findtext("title", "")
        traffic = parse_traffic(node.findtext(f"{HT}approx_traffic", ""))
        pub = node.findtext("pubDate", "")
        try:
            ts = parsedate_to_datetime(pub).timestamp()
        except (TypeError, ValueError):
            ts = time.time()
        news = node.findall(f"{HT}news_item")
        titles = [n.findtext(f"{HT}news_item_title", "") for n in news]
        pubs = {n.findtext(f"{HT}news_item_source", "") for n in news} - {""}
        first_url = news[0].findtext(f"{HT}news_item_url", "") if news else ""
        it = Item(title=unescape(titles[0]) if titles else term, url=first_url, publisher="Google Trends",
                  published=ts, feed="trends", related_publishers=pubs, traffic=traffic)
        it.keywords = keywords(term + " " + " ".join(titles))
        items.append(it)
    return items


def fetch_google_news(url: str, feed: str) -> list[Item]:
    raw = get(url)
    if not raw:
        return []
    items = []
    for e in feedparser.parse(raw).entries:
        title, pub = strip_publisher(e.get("title", ""))
        publisher = e.get("source", {}).get("title", pub) or pub
        # Google News bundles related coverage of the same story in the summary <li>s
        related = set(re.findall(r'<font color="#6f6f6f">([^<]+)</font>', e.get("summary", "")))
        it = Item(title=title, url=e.get("link", ""), publisher=publisher, published=entry_time(e),
                  feed=feed, related_publishers=related | {publisher})
        it.keywords = keywords(title)
        items.append(it)
    return items


def fetch_publisher(name: str, url: str) -> list[Item]:
    raw = get(url)
    if not raw:
        return []
    items = []
    for e in feedparser.parse(raw).entries[:40]:
        title = unescape(e.get("title", "")).strip()
        it = Item(title=title, url=e.get("link", ""), publisher=name, published=entry_time(e), feed="publisher")
        it.keywords = keywords(title)
        items.append(it)
    return items


def fetch_hacker_news(top_n: int = 30) -> list[Item]:
    raw = get(SRC["hacker_news"])
    if not raw:
        return []
    ids = json.loads(raw)[:top_n]

    def one(i):
        d = get(f"https://hacker-news.firebaseio.com/v0/item/{i}.json")
        return json.loads(d) if d else None

    with ThreadPoolExecutor(8) as ex:
        stories = [s for s in ex.map(one, ids) if s and s.get("title")]
    items = []
    for s in stories:
        it = Item(title=s["title"], url=s.get("url") or f"https://news.ycombinator.com/item?id={s['id']}",
                  publisher="Hacker News", published=float(s.get("time", time.time())), feed="hn",
                  points=int(s.get("score", 0)))
        it.keywords = keywords(s["title"])
        items.append(it)
    return items


def fetch_all() -> list[Item]:
    jobs = [(fetch_google_trends, ()),
            (fetch_google_news, (SRC["google_news_top"], "gnews_top")),
            (fetch_hacker_news, ())]
    jobs += [(fetch_google_news, (u, "gnews_topic")) for u in SRC["google_news_topics"]]
    jobs += [(fetch_publisher, (n, u)) for n, u in SRC["publishers"].items()]
    with ThreadPoolExecutor(12) as ex:
        futures = [ex.submit(f, *a) for f, a in jobs]
        items = [it for fu in futures for it in (fu.result() or [])]
    cutoff = time.time() - TCFG["max_age_hours"] * 3600
    return [i for i in items if i.published >= cutoff and len(i.keywords) >= 2]


# ---------------------------------------------------------------- grouping
def similarity(a: set, b: set) -> float:
    shared = a & b
    if len(shared) < 2:
        return 0.0
    return len(shared) / min(len(a), len(b))


def cluster(items: list[Item], threshold: float = 0.5) -> list[Topic]:
    topics: list[Topic] = []
    # strongest signals first so they become the cluster "anchor"
    items = sorted(items, key=lambda i: (i.traffic, len(i.related_publishers), i.points), reverse=True)
    for it in items:
        best, best_sim = None, 0.0
        for t in topics:
            s = max(similarity(it.keywords, o.keywords) for o in t.items[:6])
            if s > best_sim:
                best, best_sim = t, s
        if best and best_sim >= threshold:
            best.items.append(it)
            best.keywords |= it.keywords if len(best.keywords) < 30 else set()
            best.publishers |= {it.publisher} | it.related_publishers
        else:
            topics.append(Topic(title=it.title, keywords=set(it.keywords), items=[it],
                                publishers={it.publisher} | it.related_publishers))
    for t in topics:
        t.publishers -= {"Google Trends", "Hacker News", ""}
        t.newest = max(i.published for i in t.items)
        # headline: prefer a direct publisher/news title (cleaner English)
        t.title = next((i.title for i in t.items if i.feed in ("publisher", "gnews_top", "gnews_topic")), t.title)
    return topics


# ---------------------------------------------------------------- scoring
def score(t: Topic) -> None:
    traffic = max((i.traffic for i in t.items), default=0)
    points = max((i.points for i in t.items), default=0)
    feeds = {i.feed for i in t.items}
    age_h = max(0.0, (time.time() - t.newest) / 3600)

    s = len(t.publishers) * 10
    s += math.log10(traffic + 1) * 12
    s += points / 25
    s += 5 * len(feeds & {"trends", "gnews_top", "hn"})
    s += 8 if t.keywords & BREAKING_WORDS else 0
    t.score = s * (0.5 ** (age_h / 6))      # halves every 6 hours

    b = TCFG["breaking"]
    story_age_min = (time.time() - min(i.published for i in t.items)) / 60
    fresh = t.age_minutes <= b["max_age_minutes"] and story_age_min <= b["max_story_age_minutes"]
    wide = (len(t.publishers) >= b["min_publishers"] and len(t.items) >= b["min_sources"]
            and t.score >= b["min_score"])
    spike = traffic >= b["min_trend_traffic"] and len(t.publishers) >= 2
    t.is_breaking = fresh and (wide or spike)


# ---------------------------------------------------------------- repeat check
def load_posted() -> list[dict]:
    path = DATA_DIR / "posted.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def already_posted(t: Topic, posted: list[dict]) -> bool:
    """True if this story (or a roundup slide about it) went out within the repeat window."""
    cutoff = time.time() - TCFG["repeat_window_hours"] * 3600
    for p in posted:
        if p.get("posted_at", 0) < cutoff:
            continue
        for kw in [p.get("keywords", [])] + p.get("story_keywords", []):
            if similarity(t.keywords, set(kw)) >= 0.5:
                return True
    return False


def is_english(title: str) -> bool:
    """The page is in English: skip stories with no English headline (they duplicate English ones)."""
    letters = [c for c in title if c.isalpha()]
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) >= 0.7


# ---------------------------------------------------------------- public API
def get_trending(limit: int = 15, exclude_posted: bool = True) -> list[Topic]:
    topics = cluster(fetch_all())
    for t in topics:
        score(t)
    posted = load_posted() if exclude_posted else []
    fresh = [t for t in topics if is_english(t.title) and not already_posted(t, posted)]
    fresh.sort(key=lambda t: (t.is_breaking, t.score), reverse=True)
    return fresh[:limit]


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    started = time.time()
    topics = get_trending(15)
    print(f"Top {len(topics)} stories ({time.time() - started:.0f}s):\n")
    for n, t in enumerate(topics, 1):
        flag = "🔴 BREAKING" if t.is_breaking else "          "
        print(f"{n:2}. {flag} score={t.score:5.1f}  outlets={len(t.publishers):2}  age={t.age_minutes:4}m  {t.title[:90]}")
    out = DATA_DIR / "latest_trends.json"
    out.write_text(json.dumps([t.to_dict() for t in topics], ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nFull details saved to {out.relative_to(out.parent.parent)}")
