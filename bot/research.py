"""M3 — Study step.

1. rate_topics(): AI rates trending stories — is this worth a post on an informative page?
2. study():       reads 2–4 real articles about a story and builds a checked fact sheet.

Run:  .venv\\Scripts\\python -m bot.research        (studies the best story right now)
      .venv\\Scripts\\python -m bot.research 3      (studies the best 3)
"""
from __future__ import annotations

import calendar
import json
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import feedparser
import requests
import trafilatura

from bot.ai import AIError, ask_json
from bot import ai
from bot.config import DATA_DIR
from bot.trends import Topic, get_trending

BROWSER_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                            "(KHTML, like Gecko) Chrome/130 Safari/537.36"}
MIN_ARTICLE_CHARS = 800
MAX_ARTICLE_CHARS = 5000
MAX_ARTICLES = 4
MIN_ARTICLES = 2                # a story must be confirmed by 2+ readable articles
MAX_ARTICLE_AGE_HOURS = 72      # never study articles older than 3 days (stops last year's numbers)
MIN_WORTH = 6
SKIP_URL_PARTS = ("news.google.com", "/video", "youtube.com", "/live-updates", "/photos/", "/gallery/")

PAGE_PERSONA = ("You run an Instagram page that explains trending news to beginners in India and worldwide, "
                "in the style of pages like 'World in Last 24 Hrs', 'Daily Brew' and 'Marketing Insiders'. "
                "You are accurate, neutral and non-political in tone.")


# ======================================================================== 1. rating
RATE_PROMPT = """Rate each trending story for our page.

worth (1-10): how good is it for a beginner-friendly explainer post?
  HIGH (7-10): economy & money, business moves, tech & AI, science & space, big policy/law changes,
               major world events, big sports moments, things that change people's daily lives.
  LOW  (1-4):  exam admit cards / result notices, shopping deals, match previews, celebrity gossip,
               routine stock-market closes, pre-market "futures" updates, local crime,
               vague "live updates" with no clear event,
               politicians or parties accusing/attacking/insulting each other (statements, jibes, slogans)
               — report what a law/policy/decision DOES, never the political blame game.
sensitive (true/false): true ONLY for communal/religious conflict, hate, graphic violence, sexual crime,
               suicide, or unconfirmed rumours. Also true when the debate is mainly about religion, caste, a religious
               animal/practice/place (e.g. cow laws, conversion, temple/mosque disputes) - these inflame, not inform.
               Debate must be about policy, money, technology, lifestyle or rules - not faith or identity. Disasters and accidents are NOT sensitive (report factually).
category: one of economy, business, tech, science, world, india, sports, health, environment, other.
debate (1-10): how much do ordinary people DISAGREE or argue about this in daily life? We want stories that
               spark comments because reasonable people see them differently.
  HIGH (7-10): new laws/rules people split on (social-media age limits, work hours, reservations/quotas, taxes,
               subsidies, bans), AI replacing jobs, EV vs petrol, big tech vs regulators, privacy vs security,
               education/exam policy, city/lifestyle trade-offs, "is X worth it" money questions,
               sports/cricket selection or rule controversies, celebrity-brand or company backlash debates.
  LOW  (1-4):  plain facts nobody argues about (a launch date, a data release, a weather report).
  A debate story still needs a clear real event behind it. Political blame games stay LOW worth (see above).
angle: one short line — the most interesting thing to explain to a beginner. For high-debate stories, state
       the question people are split on, neutrally (e.g. "Should kids under 16 be banned from social media?").

Stories:
{stories}

Answer JSON: {{"ratings": [{{"i": <number>, "worth": <1-10>, "debate": <1-10>, "sensitive": <bool>, "category": "...", "angle": "..."}}]}}"""


def rate_topics(topics: list[Topic]) -> list[tuple[Topic, dict]]:
    """Returns (topic, rating) for postable stories, best first. Breaking stories keep priority."""
    lines = [f"{n}. {'[BREAKING] ' if t.is_breaking else ''}{t.title} "
             f"({len(t.publishers)} outlets, {t.age_minutes} min ago)" for n, t in enumerate(topics, 1)]
    data = ask_json(RATE_PROMPT.format(stories="\n".join(lines)), system=PAGE_PERSONA)
    rows = data if isinstance(data, list) else data.get("ratings", []) if isinstance(data, dict) else []
    ratings = {int(r["i"]): r for r in rows if isinstance(r, dict) and str(r.get("i", "")).isdigit()}
    picked = []
    for n, t in enumerate(topics, 1):
        r = ratings.get(n)
        if r and int(r.get("worth", 0)) >= MIN_WORTH and not r.get("sensitive"):
            picked.append((t, r))
    for _, r in picked:
        r["debate"] = max(1, min(10, int(r.get("debate") or 1)))
    # debate-worthy stories get far more comments/shares/reach, so they rank first (breaking still wins)
    picked.sort(key=lambda p: (p[0].is_breaking, int(p[1]["worth"]) + 2 * p[1]["debate"], p[0].score), reverse=True)
    return picked


# ======================================================================== 2. reading articles
def _domain(url: str) -> str:
    return urllib.parse.urlparse(url).netloc.removeprefix("www.")


def find_article_urls(topic: Topic) -> list[tuple[str, str]]:
    """(publisher, url) candidates: direct links from the feeds, then a Bing News search."""
    cands = [(s.publisher, s.url) for s in topic.items
             if s.url and s.feed in ("publisher", "trends", "hn")]
    try:
        r = requests.get("https://www.bing.com/news/search", params={"q": topic.title[:150], "format": "rss"},
                         headers=BROWSER_UA, timeout=20)
        for e in feedparser.parse(r.content).entries[:12]:
            if e.get("published_parsed"):                     # Bing can return year-old articles
                age_h = (time.time() - calendar.timegm(e.published_parsed)) / 3600
                if age_h > MAX_ARTICLE_AGE_HOURS:
                    continue
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(e.link).query)
            url = qs.get("url", [e.link])[0]
            name = re.sub(r"\s+on MSN$", "", e.get("news_source", "")).strip()
            cands.append((name or _domain(url), url))
    except requests.RequestException:
        pass
    out, domains = [], set()
    for pub, url in cands:
        d = _domain(url)
        if d in domains or any(p in url for p in SKIP_URL_PARTS):
            continue
        domains.add(d)
        out.append((pub if pub not in ("Google Trends", "") else d, url))
    return out[:8]


def _read(pub_url):
    pub, url = pub_url
    try:
        r = requests.get(url, headers=BROWSER_UA, timeout=20)
        if r.status_code != 200:
            return None
        text = trafilatura.extract(r.text, include_comments=False, include_tables=False) or ""
        if len(text) < MIN_ARTICLE_CHARS:
            return None
        meta = trafilatura.extract_metadata(r.text)        # second guard: the article's own date
        if meta and meta.date:
            try:
                age_h = (time.time() - datetime.fromisoformat(meta.date[:10]).replace(
                    tzinfo=timezone.utc).timestamp()) / 3600
                if age_h > MAX_ARTICLE_AGE_HOURS + 24:      # +24h: page dates are day-precision
                    return None
            except ValueError:
                pass
        return {"publisher": pub, "url": url, "text": text[:MAX_ARTICLE_CHARS]}
    except requests.RequestException:
        return None


def read_articles(topic: Topic) -> list[dict]:
    with ThreadPoolExecutor(8) as ex:
        arts = [a for a in ex.map(_read, find_article_urls(topic)) if a]
    return arts[:MAX_ARTICLES]


# ======================================================================== 3. fact sheet
STUDY_PROMPT = """Study this news story using ONLY the articles below, then write a fact sheet a beginner can learn from.

Story: {title}
Suggested angle: {angle}

{articles}

RULES
- Every key fact must come from the articles and cite their numbers in "sources", e.g. [1, 3].
- Copy numbers exactly as the articles state them. Never invent numbers, names, dates or quotes.
- If articles disagree (different numbers, claims), list it in "conflicts" and use the most-cited version in facts.
- "background" and "jargon" may use general knowledge, but only well-established, non-time-sensitive facts.
- Plain, simple English. No opinions.
- "perspectives": if the story is something people disagree about, list the 2-3 main viewpoints AS STATED in the
  articles, each attributed ("held_by": who says it, e.g. "supporters", "industry groups", "the government",
  "critics", "parents' groups") with its source numbers. Describe each side's argument in its strongest, fairest form.
  Describe viewpoints by their ARGUMENT, not by party. Avoid party names, insults and loaded slogans - rephrase an
  insult as the underlying concern ("critics worry it will be misused"). Never invent a viewpoint. If the articles show no real disagreement, leave it empty.

Answer JSON:
{{
  "headline": "short plain-English headline (max 12 words)",
  "category": "economy|business|tech|science|world|india|sports|health|environment|other",
  "what_happened": "2-3 simple sentences",
  "key_facts": [{{"fact": "one clear fact", "sources": [1]}}],
  "background": "2-3 sentences: why is this happening / what led here",
  "why_it_matters": "2-3 sentences: impact on ordinary people",
  "who_is_affected": "short",
  "jargon": [{{"term": "word a beginner may not know", "simple": "plain meaning"}}],
  "whats_next": "1-2 sentences, only if the articles say so, else empty",
  "conflicts": ["..."],
  "perspectives": [{{"view": "the argument in one plain sentence", "held_by": "who says it", "sources": [1]}}],
  "confidence": "high|medium|low"
}}
Give 4-8 key_facts."""

NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(s: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM_RE.findall(s)}


def verify_facts(sheet: dict, articles: list[dict]) -> None:
    """Keep a fact only if it cites real sources and every number in it appears in those sources."""
    texts = {i: a["text"].replace(",", "") for i, a in enumerate(articles, 1)}
    kept, dropped = [], []
    for f in sheet.get("key_facts", []):
        f["fact"] = re.sub(r"\s*\[\d+(?:,\s*\d+)*\]", "", f.get("fact", "")).strip()
        srcs = [int(s) for s in f.get("sources", []) if str(s).isdigit() and int(s) in texts]
        nums = _numbers(f["fact"])
        ok = bool(srcs) and all(any(n in texts[s] for s in srcs) for n in nums)
        if ok:
            f["sources"] = srcs
            f["confirmed_by"] = len(srcs)
            kept.append(f)
        else:
            dropped.append(f.get("fact", ""))
    sheet["key_facts"] = kept
    sheet["dropped_unverified"] = dropped


def study(topic: Topic, rating: dict | None = None) -> dict | None:
    """Build a verified fact sheet for one story, or None if it can't be studied reliably."""
    cands = find_article_urls(topic)
    articles = read_articles(topic)
    print(f"  study: '{topic.title[:60]}' -> {len(cands)} links, {len(articles)} readable articles")
    if len(articles) < MIN_ARTICLES:
        print(f"  study: skipped — needs at least {MIN_ARTICLES} readable articles to cross-check facts")
        return None
    block = "\n\n".join(f"[{i}] {a['publisher']}\n{a['text']}" for i, a in enumerate(articles, 1))
    try:
        sheet = ask_json(STUDY_PROMPT.format(title=topic.title, angle=(rating or {}).get("angle", ""),
                                             articles=block), system=PAGE_PERSONA, temperature=0.2)
    except AIError as e:
        print(f"  study: AI failed: {str(e)[:200]}")
        return None
    if not isinstance(sheet, dict):
        return None
    for key in ("headline", "what_happened", "background", "why_it_matters", "who_is_affected", "whats_next"):
        sheet[key] = str(sheet.get(key) or "")
    for key in ("key_facts", "jargon", "conflicts", "perspectives"):
        sheet[key] = sheet.get(key) if isinstance(sheet.get(key), list) else []
    sheet["category"] = sheet.get("category") or (rating or {}).get("category", "other")
    sheet["confidence"] = sheet.get("confidence") or "medium"
    if not sheet["headline"] or not sheet["what_happened"]:
        return None
    verify_facts(sheet, articles)
    print(f"  study: {len(sheet['key_facts'])} verified facts, {len(sheet['dropped_unverified'])} dropped")
    if len(sheet["key_facts"]) < 3:
        return None                         # not enough verified facts to make a trustworthy post
    sheet.update({
        "topic_title": topic.title,
        "is_breaking": topic.is_breaking,
        "keywords": topic.fingerprint,
        "worth": (rating or {}).get("worth"),
        "debate": (rating or {}).get("debate"),
        "sources": [{"n": i, "publisher": a["publisher"], "url": a["url"]} for i, a in enumerate(articles, 1)],
        "studied_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": ai.last_model_used,
    })
    return sheet


def best_fact_sheets(count: int = 1, rated: list[tuple[Topic, dict]] | None = None) -> list[dict]:
    """Full M2+M3 pipeline: trending -> rate -> study until `count` good fact sheets exist."""
    rated = rated if rated is not None else rate_topics(get_trending(15))
    from bot.trends import similarity
    sheets = []
    for topic, rating in rated:
        # never study two versions of the same story (e.g. two "delimitation" clusters)
        if any(similarity(topic.keywords, set(s["keywords"])) >= 0.4 for s in sheets):
            continue
        sheet = study(topic, rating)
        if sheet:
            sheets.append(sheet)
            if len(sheets) >= count:
                break
    return sheets


# ======================================================================== CLI
def _print(sheet: dict) -> None:
    print("=" * 78)
    print(f"{'🔴 BREAKING  ' if sheet['is_breaking'] else ''}[{sheet['category']}] worth={sheet['worth']}  "
          f"confidence={sheet['confidence']}  model={sheet['model']}")
    print(f"HEADLINE: {sheet['headline']}\n")
    print(f"What happened: {sheet['what_happened']}\n")
    print("Key facts:")
    for f in sheet["key_facts"]:
        print(f"  • {f['fact']}  {f['sources']}")
    if sheet["dropped_unverified"]:
        print(f"  (dropped {len(sheet['dropped_unverified'])} unverifiable fact(s))")
    print(f"\nBackground: {sheet['background']}")
    print(f"Why it matters: {sheet['why_it_matters']}")
    if sheet.get("jargon"):
        print("Jargon: " + "; ".join(f"{j['term']} = {j['simple']}" for j in sheet["jargon"]))
    if sheet.get("conflicts"):
        print("⚠ Conflicts: " + " | ".join(sheet["conflicts"]))
    print("Sources: " + ", ".join(s["publisher"] for s in sheet["sources"]))


if __name__ == "__main__":
    import sys
    import time
    sys.stdout.reconfigure(encoding="utf-8")
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    t0 = time.time()
    topics = get_trending(15)
    rated = rate_topics(topics)
    print(f"{len(rated)} of {len(topics)} stories passed the AI rating:")
    for t, r in rated:
        print(f"  worth={r['worth']:>2} [{r['category']}] {t.title[:80]}")
    skipped = [t.title[:80] for t in topics if t not in [p[0] for p in rated]]
    print(f"Skipped ({len(skipped)}): " + " | ".join(skipped))
    sheets = best_fact_sheets(n, rated)
    (DATA_DIR / "latest_factsheets.json").write_text(json.dumps(sheets, ensure_ascii=False, indent=2),
                                                     encoding="utf-8")
    for s in sheets:
        _print(s)
    print(f"\nDone in {time.time() - t0:.0f}s. Saved to data/latest_factsheets.json")
