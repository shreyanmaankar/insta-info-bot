"""M4 — Caption writer.

Turns a verified fact sheet (M3) into:
  - image_hook:  the very strong headline printed on the post image (M5)
  - caption:     hook line -> simple explanation -> why it matters -> simple meanings -> CTA -> hashtags
  - alt_text:    accessibility description for Instagram

Run:  .venv\\Scripts\\python -m bot.caption           (uses data/latest_factsheets.json)
      .venv\\Scripts\\python -m bot.caption --fresh   (finds + studies a new story first)
"""
from __future__ import annotations

import json
import re

from bot.ai import AIError, ask_json
from bot.config import DATA_DIR, secret
from bot.research import PAGE_PERSONA

MAX_CAPTION = 2200          # Instagram hard limit
MAX_HASHTAGS = 5            # Instagram allows max 5 hashtags per post
MAX_HOOK_LINE = 125         # characters visible before "... more"
MAX_IMAGE_HOOK_WORDS = 16

CAPTION_PROMPT = """Write an Instagram post from this VERIFIED fact sheet.

FACT SHEET:
{sheet}

NEUTRALITY (very important — many stories here are debated, we show every side and pick none):
- Never say or hint which side is right. No loaded words ("shocking", "slams", "disaster", "genius", "finally").
- Attribute every claim ("supporters say…", "critics argue…", "the government says…"), never state a side's claim as fact.
- Give each side its strongest, fairest argument in similar length and tone. Do not end on one side's point.
- Never quote slogans, insults or emotional labels from either side - state the underlying argument calmly.
- Facts stay facts; opinions stay attributed. No parties, politicians or religions praised or insulted.

1) image_hook — the big ALL-CAPS headline printed over the photo. This decides if people stop scrolling.
   - 8-{max_words} words, written like a punchy news headline that tells the story AND creates curiosity, e.g.
       "<COUNTRY> PROPOSES <AMOUNT> PAYOUT TO FAMILIES FOR THIRD CHILD AND BEYOND"
       "<CEO> SAYS <PRODUCT> WAS MADE WITH ZERO <THING>"
       "EVERYONE EXPECTED <A>. <SUBJECT> JUST DID <B>"
   - must be true to the facts. NO fake urgency, NO "you won't believe", NO political side-taking, NO emojis
   - if the fact sheet has "perspectives" (a debated story), make the headline the TENSION or the open QUESTION,
     neutral and two-sided, e.g. "SHOULD UNDER-16s BE BANNED FROM SOCIAL MEDIA? <COUNTRY> SAYS YES. CRITICS SAY NO"
     or "<LAW> PASSES. SUPPORTERS SAY IT <CALM BENEFIT>, CRITICS WORRY <CALM CONCERN>" - never a verdict,
     never a quoted insult or slogan, never party names
   - highlight_words: 2-4 single words copied exactly from image_hook (names, numbers, key nouns) to colour saffron

1b) photo_subjects — 1-3 real, photographable things with a Wikipedia page, most important first:
    people (full name), organisations/companies, landmark buildings, cities/countries.
    Prefer a PERSON or a BUILDING over an abstract thing (e.g. "Parliament House New Delhi", not "Lok Sabha";
    "Reserve Bank of India", "Narendra Modi"). Add " logo" only for a company where the logo is the subject.
    Never list a bare country/continent name (e.g. "India") — it returns random landscapes.
    scene_query — 2-5 word stock-photo search for the general scene (e.g. "stock market screens", "earthquake damage").

1c) slides — exactly 4 explanation slides for a carousel, each {{"label": "...", "title": "...", "text": "..."}}:
    labels in order: "WHAT HAPPENED", "KEY NUMBERS", "WHY IT MATTERS", "WHAT'S NEXT".
    title: max 8 words, ALL CAPS. text: max 40 words, very simple English.
    roundup_line — one sentence (max 25 words) summarising the story for a daily news roundup.

2) caption — beginner-friendly, like 'World in Last 24 Hrs' / 'Daily Brew' style:
   Line 1: a strong hook sentence (max {max_hook} characters, can include 1 emoji) — different wording from image_hook.
   Blank line.
   "📌 What happened" — 2-3 short sentences, explain like to a 15-year-old.
   "🔍 Key points" — 3-5 bullet lines starting with "•", short, with the important numbers.
   "⚖️ Both sides" — ONLY if the fact sheet has "perspectives": 2-3 bullets, one per viewpoint, each starting with
       who says it ("• Supporters say …", "• Critics say …"), equally fair. Then say clearly: we don't take a side.
   "💡 Why it matters to you" — 2-3 sentences, practical impact on ordinary people.
   "📖 Simple meanings" — 1-3 jargon words as "Word = plain meaning" (skip section if no jargon).
   "🔮 What's next" — 1 sentence (skip if the fact sheet has nothing).
   Then one engaging question to the audience (to get comments) — for debated stories ask something like
   "Where do you stand? Tell us in the comments (and be kind to people who disagree)" - without hinting an answer.
   Then: "Follow {handle} for daily news, explained simply 🧡"
   Then: "Sources: <publishers>"
   Use ONLY facts from the fact sheet. Copy numbers exactly. Short paragraphs, plenty of line breaks.

3) hashtags — exactly {max_tags} relevant hashtags (mix of broad + specific, no spaces).

4) alt_text — one sentence describing the image for blind users (saffron news card with the headline).

5b) tone — "somber" ONLY if the news itself is a tragedy that just happened: deaths, injuries, disasters, accidents,
    attacks, war casualties, serious crime. Court cases, trials, elections, policy, business, sport and other
    developments are "normal" even when their topic is dark (e.g. a trial ABOUT past killings is "normal").
    Somber posts get a quiet dark design, never a cheerful one.

5) music_mood — ONE word for the background music that fits the story's feeling:
   dramatic, suspense, inspiring, upbeat, calm, emotional, energetic, tech or news.
   (e.g. war/disaster = dramatic, record/achievement = inspiring, gadget launch = tech, loss/tragedy = emotional)

Answer JSON:
{{"image_hook": "...", "highlight_words": ["...", "..."], "hook_options": ["...", "...", "..."],
  "photo_subjects": ["..."], "scene_query": "...", "slides": [{{"label": "...", "title": "...", "text": "..."}}],
  "roundup_line": "...", "caption": "...", "hashtags": ["#...", ...], "alt_text": "...",
  "music_mood": "...", "tone": "normal|somber"}}"""

NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _nums(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM_RE.findall(text)}


def _sheet_for_prompt(sheet: dict) -> dict:
    keep = ("headline", "category", "what_happened", "key_facts", "background", "why_it_matters",
            "who_is_affected", "jargon", "whats_next", "perspectives", "debate")
    s = {k: sheet.get(k) for k in keep}
    s["key_facts"] = [f["fact"] for f in sheet.get("key_facts", [])]
    s["publishers"] = sorted({src["publisher"] for src in sheet.get("sources", [])})
    return s


def check_post(post: dict, sheet: dict, handle: str) -> list[str]:
    """Return a list of problems (empty list = good)."""
    problems = []
    allowed = _nums(json.dumps(_sheet_for_prompt(sheet), ensure_ascii=False)) | _nums(handle)
    allowed |= {str(i) for i in range(0, 11)}            # small counting numbers are fine
    slide_text = " ".join(f"{s.get('title', '')} {s.get('text', '')}" for s in post.get("slides", []))
    for field, text in (("image_hook", post.get("image_hook", "")), ("caption", post.get("caption", "")),
                        ("slides", slide_text), ("roundup_line", post.get("roundup_line", ""))):
        bad = _nums(text) - allowed
        if bad:
            problems.append(f"{field} has numbers not in the fact sheet: {', '.join(sorted(bad))}")
    hook = post.get("image_hook", "")
    if not hook or len(hook.split()) > MAX_IMAGE_HOOK_WORDS:
        problems.append(f"image_hook must be 1-{MAX_IMAGE_HOOK_WORDS} words")
    hook_words = {w.strip(".,!?:;'’\"").lower() for w in hook.split()}
    hl = [w for w in post.get("highlight_words", []) if str(w).strip(".,!?:;'’\"").lower() in hook_words]
    if not hl:
        problems.append("highlight_words must be 2-4 words copied exactly from image_hook")
    if len(post.get("slides", [])) != 4:
        problems.append("slides must contain exactly 4 slides")
    if not post.get("photo_subjects") and not post.get("scene_query"):
        problems.append("give photo_subjects and scene_query")
    first_line = post.get("caption", "").strip().split("\n")[0]
    if len(first_line) > MAX_HOOK_LINE:
        problems.append(f"first caption line is {len(first_line)} chars (max {MAX_HOOK_LINE})")
    if len(final_caption(post)) > MAX_CAPTION:
        problems.append(f"caption too long ({len(final_caption(post))} chars, max {MAX_CAPTION})")
    return problems


def _clean_tags(tags) -> list[str]:
    out = []
    for t in tags or []:
        t = "#" + re.sub(r"[^\w]", "", str(t).lstrip("#"))
        if len(t) > 2 and t.lower() not in (x.lower() for x in out):
            out.append(t)
    return out[:MAX_HASHTAGS]


def _credits_line(credits: list[str]) -> str:
    credits = [c for c in dict.fromkeys(credits or []) if c]
    return ("📷 Photos: " + "; ".join(credits)) if credits else ""


def final_caption(post: dict, credits: list[str] | None = None) -> str:
    """The exact text that will be published (photo credits go just above the hashtags)."""
    body = post.get("caption", "").strip()
    body = re.sub(r"(?m)^\s*#\w+(\s+#\w+)*\s*$", "", body).rstrip()    # remove stray hashtag lines
    parts = [body, _credits_line(credits), " ".join(_clean_tags(post.get("hashtags")))]
    return "\n\n".join(p for p in parts if p).strip()


def roundup_caption(posts: list[dict], credits: list[str] | None = None) -> str:
    """Caption for the 24-hour roundup carousel, built from already-verified posts (no new AI text)."""
    handle = secret("IG_HANDLE", required=False) or ""
    nums = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣"]
    lines = ["🌍 What just happened around the world in the last 24 hours? Swipe ➡️", ""]
    for n, p in enumerate(posts):
        lines.append(f"{nums[n]} {p.get('headline') or p['image_hook'].title()}")
        lines.append(p.get("roundup_line", ""))
        lines.append("")
    lines += ["Which story surprised you the most? Tell us in the comments 👇", "",
              f"Follow {handle} for daily news, explained simply 🧡"]
    pubs = sorted({s for p in posts for s in p.get("publishers", [])})
    if pubs:
        lines += ["", "Sources: " + ", ".join(pubs[:8])]
    tags = ["#DailyNews", "#NewsRoundup", "#WorldNews", "#IndiaNews", "#NewsExplained"]
    body = "\n".join(lines).strip()
    return "\n\n".join(p for p in [body, _credits_line(credits), " ".join(tags)] if p)[:MAX_CAPTION]


def write_post(sheet: dict, tries: int = 3) -> dict | None:
    handle = secret("IG_HANDLE", required=False) or "@yourpage"
    prompt = CAPTION_PROMPT.format(sheet=json.dumps(_sheet_for_prompt(sheet), ensure_ascii=False, indent=1),
                                   max_words=MAX_IMAGE_HOOK_WORDS, max_hook=MAX_HOOK_LINE,
                                   handle=handle, max_tags=MAX_HASHTAGS)
    feedback = ""
    for _ in range(tries):
        try:
            post = ask_json(prompt + feedback, system=PAGE_PERSONA, temperature=0.7)
        except AIError:
            return None
        if not isinstance(post, dict):
            continue
        post["hashtags"] = _clean_tags(post.get("hashtags"))
        problems = check_post(post, sheet, handle)
        if not problems:
            post["final_caption"] = final_caption(post)
            post["headline"] = sheet.get("headline")
            post["is_breaking"] = sheet.get("is_breaking", False)
            post["keywords"] = sheet.get("keywords", [])
            post["category"] = sheet.get("category")
            post["worth"] = sheet.get("worth")
            post["debate"] = sheet.get("debate")
            post["publishers"] = sorted({s["publisher"] for s in sheet.get("sources", [])})
            hook_words = {w.strip(".,!?:;'’\"").lower() for w in post["image_hook"].split()}
            post["highlight_words"] = [w for w in post["highlight_words"]
                                       if str(w).strip(".,!?:;'’\"").lower() in hook_words][:4]
            return post
        feedback = "\n\nYOUR LAST ANSWER HAD PROBLEMS — fix them:\n- " + "\n- ".join(problems)
    return None


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    if "--fresh" in sys.argv:
        from bot.research import best_fact_sheets
        sheets = best_fact_sheets(1)
    else:
        sheets = json.loads((DATA_DIR / "latest_factsheets.json").read_text(encoding="utf-8"))
    posts = []
    for sheet in sheets:
        post = write_post(sheet)
        if not post:
            print(f"✗ Could not write a clean caption for: {sheet.get('headline')}")
            continue
        posts.append(post)
        print("=" * 70)
        print(f"IMAGE HOOK : {post['image_hook']}   (highlight: {post.get('highlight_words')})")
        print(f"PHOTOS     : {post.get('photo_subjects')}  scene: {post.get('scene_query')}")
        for s in post.get("slides", []):
            print(f"  SLIDE {s['label']}: {s['title']} — {s['text']}")
        print(f"Other hooks: {' | '.join(post.get('hook_options', []))}")
        print(f"ALT TEXT   : {post.get('alt_text')}")
        print(f"CAPTION ({len(post['final_caption'])} chars):\n")
        print(post["final_caption"])
    (DATA_DIR / "latest_posts.json").write_text(json.dumps(posts, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\nSaved to data/latest_posts.json")
