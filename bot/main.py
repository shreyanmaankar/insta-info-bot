"""M7 — Scheduler brain. Run this every ~15 minutes (M8 does it in the cloud).

Each run decides ONE action:
  1. a time slot is due (00,03,...,21 IST, within the grace window) and not done yet
       - skip it if a breaking post went out in the last 60 min
       - 21:00 -> 24-hour roundup carousel, 09:00/15:00 -> deep-dive carousel, others -> single post
  2. otherwise, breaking news exists and the caps allow it -> single breaking post
  3. otherwise -> nothing

Run:  .venv\\Scripts\\python -m bot.main                  (real: decides and POSTS)
      .venv\\Scripts\\python -m bot.main --dry-run        (decides + builds everything, posts nothing)
      .venv\\Scripts\\python -m bot.main --dry-run --now "2026-11-30 21:05"   (pretend it is that time)
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time
import traceback
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from bot.config import CFG, DATA_DIR, OUTPUT_DIR

S = CFG["schedule"]
L = CFG["limits"]
TZ = ZoneInfo(S["timezone"])
LOG = DATA_DIR / "run_log.jsonl"


# ===================================================================== decision (pure, testable)
@dataclass
class Decision:
    action: str                 # "slot" | "skip_slot" | "breaking" | "nothing"
    post_type: str = ""         # "single" | "deep_dive" | "roundup"
    slot_key: str = ""          # e.g. "2026-11-30 21:00"
    reason: str = ""


def slot_type(hhmm: str) -> str:
    if hhmm in S.get("roundup_slots", []):
        return "roundup"
    if hhmm in S.get("deep_dive_slots", []):
        return "deep_dive"
    return "single"


def due_slot(now: datetime, history: list[dict]) -> str | None:
    """The slot key whose window [slot, slot+grace] contains `now` and was not handled yet."""
    done = {h.get("slot_key") for h in history if h.get("slot_key")}
    grace = timedelta(minutes=S["slot_grace_minutes"])
    for day in (now.date(), now.date() - timedelta(days=1)):          # 21:00 window can't cross midnight,
        for hhmm in S["slots"]:                                         # but 00:00 checks yesterday safely
            h, m = map(int, hhmm.split(":"))
            start = datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)
            key = start.strftime("%Y-%m-%d %H:%M")
            if start <= now <= start + grace and key not in done:
                return key
    return None


def decide(now: datetime, history: list[dict], breaking_available: bool | None) -> Decision:
    """breaking_available=None means 'not checked yet' (we only fetch trends when it matters)."""
    real = [h for h in history if not h.get("dry_run") and h.get("media_id")]
    ts = now.timestamp()
    key = due_slot(now, history)
    if key:
        skip_window = S["skip_slot_if_breaking_within_minutes"] * 60
        recent_breaking = [h for h in real if h.get("is_breaking") and ts - h["posted_at"] < skip_window
                           and h.get("post_type") == "single" and not h.get("slot_key")]
        ptype = slot_type(key[-5:])
        if recent_breaking and ptype == "single":
            return Decision("skip_slot", ptype, key, "breaking post went out in the last "
                                                      f"{S['skip_slot_if_breaking_within_minutes']} min")
        return Decision("slot", ptype, key, f"slot {key} IST is due")

    last_hour = [h for h in real if h.get("is_breaking") and ts - h["posted_at"] < 3600]
    last_day = [h for h in real if ts - h["posted_at"] < 86400]
    if len(last_hour) >= L["max_breaking_posts_per_hour"]:
        return Decision("nothing", reason=f"breaking cap reached ({len(last_hour)} in the last hour)")
    if len(last_day) >= L["max_posts_per_day"]:
        return Decision("nothing", reason=f"daily cap reached ({len(last_day)} in 24 h)")
    if breaking_available is None:
        return Decision("check_breaking", reason="no slot due; checking for breaking news")
    if breaking_available:
        return Decision("breaking", "single", "", "breaking news found")
    return Decision("nothing", reason="no slot due and no new breaking news")


# ===================================================================== pipeline
def make_post(post_type: str, breaking_only: bool = False):
    """Trending -> rate -> study -> caption -> render. Returns (images, caption, meta) or None."""
    from bot.caption import final_caption, roundup_caption, write_post
    from bot.render import build_post
    from bot.research import rate_topics, study
    from bot.trends import get_trending

    stamp = datetime.now(TZ).strftime("%Y%m%d-%H%M")
    out = OUTPUT_DIR / "runs" / f"{stamp}-{post_type}"

    if post_type == "roundup":
        topics = get_trending(20, exclude_posted=False)
        rated = rate_topics(topics)
        print(f"  {len(topics)} candidate stories, {len(rated)} passed the AI rating")
        posts, seen = [], []
        from bot.trends import similarity
        for topic, rating in rated:
            if len(posts) >= 5:
                break
            if any(similarity(topic.keywords, s) >= 0.4 for s in seen):
                continue
            sheet = study(topic, rating)
            post = write_post(sheet) if sheet else None
            if post:
                posts.append(post)
                seen.append(topic.keywords)
        if len(posts) < 3:
            return None
        built = build_post(None, "roundup", out, others=posts)
        caption = roundup_caption(posts, built["credits"])
        meta = {"headline": "24-hour roundup", "keywords": [], "post_type": "roundup",
                "story_keywords": [p["keywords"] for p in posts], "is_breaking": False}
        return built["images"], caption, meta

    topics = get_trending(15)
    if breaking_only:
        topics = [t for t in topics if t.is_breaking]
    rated = rate_topics(topics) if topics else []
    print(f"  {len(topics)} candidate stories, {len(rated)} passed the AI rating")
    for topic, rating in rated[:6]:
        sheet = study(topic, rating)
        post = write_post(sheet) if sheet else None
        if sheet and not post:
            print("  caption: could not write a caption that passed the checks")
        if not post:
            continue
        built = build_post(post, post_type, out)
        caption = final_caption(post, built["credits"])
        meta = {**post, "post_type": post_type, "reel_image": built.get("reel_image")}
        return built["images"], caption, meta
    return None


class MetaBlocked(Exception):
    pass


def meta_blocked() -> bool:
    """Cheap pre-check. If Meta blocks the API (e.g. 'API access blocked', expired token), stop early.
    Fails loudly (GitHub email) at most once per 24 h; other runs exit quietly until access is back."""
    from bot.publish import PublishError, publishing_quota
    try:
        publishing_quota()
        return False
    except PublishError as e:
        msg = str(e)
        if not any(k in msg for k in ("blocked", "code 190", "code 10,", "code 200", "OAuthException")):
            return False                    # a normal hiccup: let the run continue and handle it
        recent = []
        try:
            for line in LOG.read_text(encoding="utf-8").splitlines()[-200:]:
                ent = json.loads(line)
                if ent.get("action") == "meta_blocked":
                    recent.append(datetime.fromisoformat(ent["at"]))
        except (FileNotFoundError, ValueError):
            pass
        if recent and datetime.now(TZ) - max(recent) < timedelta(hours=24):
            print(f"Meta API still blocked (already reported) — skipping run: {msg[:160]}")
            return True
        log({"action": "meta_blocked", "result": msg[:300]})
        raise MetaBlocked("Meta blocked the Instagram API — see CHECKLIST in the bot log / ask Claude") from e


def publish_as_reel(images, caption: str, meta: dict, history: list[dict], dry_run: bool) -> dict:
    """Every post goes out as a short Reel (the hook image, still) with mood-matched Instagram music.
    If the Reel can't be built or Instagram refuses it, the normal image/carousel post goes out instead."""
    from bot.publish import PublishError, publish
    reel = None
    cfg = CFG.get("reels", {})
    if cfg.get("enabled", False) and meta.get("post_type") != "roundup":    # the 24 h recap stays a normal swipeable post
        try:
            from bot.music import pick_track
            from bot.video import make_reel
            video = make_reel(Path(meta["reel_image"]) if meta.get("reel_image") else images[0], images[0].parent / "reel.mp4", seconds=cfg.get("seconds", 5))
            recent = {str((h.get("audio") or {}).get("audio_id")) for h in history[-20:] if h.get("audio")}
            audio = pick_track(meta.get("music_mood"), meta.get("category"), recent)
            reel = {"video": video, "audio": audio}
        except Exception as e:                                       # noqa: BLE001 — fall back to image
            print(f"  reel: could not build ({type(e).__name__}: {e}); using the image post")
    alt = meta.get("alt_text", "")
    if reel:
        try:
            res = publish(images, caption, meta, dry_run=dry_run, alt_text=alt, reel=reel)
            _story(meta, dry_run)
            a = res.get("audio")
            print(f"  reel: {cfg.get('seconds', 5)} s" + (f", music: {a['title']} – {a['artist']} [{a['mood']}]"
                                                        if a else ", no music"))
            return res
        except Exception as e:                                       # noqa: BLE001
            if isinstance(e, PublishError) and "blocked" in str(e).lower():
                raise
            print(f"  reel failed ({type(e).__name__}: {e}); posting the image instead")
    res = publish(images, caption, meta, dry_run=dry_run, alt_text=alt)
    _story(meta, dry_run)
    return res


def _story(meta: dict, dry_run: bool) -> None:
    from bot.stories import maybe_post_story
    maybe_post_story(meta, dry_run)


def log(entry: dict) -> None:
    entry = {"at": datetime.now(TZ).isoformat(timespec="seconds"), **entry}
    print(f"[{entry['at']}] {entry.get('action')}: {entry.get('reason') or entry.get('result', '')}")
    if entry.get("action") == "nothing":
        return                    # quiet runs only go to the cloud log, not the repo (no commit every 15 min)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    lines = LOG.read_text(encoding="utf-8").splitlines()[-2000:]      # keep the log small
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(now: datetime | None = None, dry_run: bool = False) -> int:
    from bot.publish import publish, remember
    from bot.trends import get_trending, load_posted

    now = now or datetime.now(TZ)
    history = load_posted()
    if not dry_run and meta_blocked():
        return 0                           # Meta blocked/refused the API: don't burn AI or spam emails
    try:                                   # M10: new shop requests -> draft issues; pick up approvals
        from bot import sponsored
        sponsored.sync(dry_run=dry_run)
    except Exception as e:                 # noqa: BLE001 — sponsored posts must never block the news
        print(f"  sponsored: sync failed ({type(e).__name__}: {e})")
    d = decide(now, history, None)

    if d.action == "slot" and d.post_type == "single":
        try:
            item = sponsored.next_approved()
        except Exception:                  # noqa: BLE001
            item = None
        if item:
            built = sponsored.build_for_posting(item)
            if built:
                images, caption, meta = built
                meta["slot_key"] = d.slot_key
                res = publish_as_reel(images, caption, meta, history, dry_run)
                if not dry_run:
                    sponsored.mark_posted(item["id"], res.get("permalink") or "")
                log({"action": "sponsored", "slot": d.slot_key, "title": meta.get("headline"),
                     "dry_run": dry_run, "result": res.get("permalink") or "practice OK"})
                return 0

    if d.action == "check_breaking":
        breaking = [t for t in get_trending(15) if t.is_breaking]
        d = decide(now, history, bool(breaking))

    if d.action == "nothing":
        log({"action": "nothing", "reason": d.reason})
        return 0
    if d.action == "skip_slot":
        if not dry_run:
            remember({"slot_key": d.slot_key, "kind": "skip", "posted_at": time.time(), "reason": d.reason})
        log({"action": "skip_slot", "slot": d.slot_key, "reason": d.reason})
        return 0

    from bot.ai import AIError
    try:
        made = make_post(d.post_type, breaking_only=(d.action == "breaking"))
    except AIError as e:          # every free model busy: try again next run (slot stays open in its window)
        log({"action": "ai_busy", "type": d.post_type, "slot": d.slot_key, "result": str(e)[:300]})
        return 0
    if not made:
        if d.slot_key and not dry_run:   # don't retry the same slot forever
            remember({"slot_key": d.slot_key, "kind": "empty", "posted_at": time.time()})
        log({"action": d.action, "type": d.post_type, "result": "no story passed all checks — nothing posted"})
        return 0
    images, caption, meta = made
    meta["slot_key"] = d.slot_key or None
    res = publish_as_reel(images, caption, meta, history, dry_run)
    log({"action": d.action, "type": d.post_type, "slot": d.slot_key, "title": res["title"],
         "images": len(images), "dry_run": dry_run,
         "result": res.get("permalink") or f"practice OK ({len(images)} images in {images[0].parent.name})"})
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    args = sys.argv[1:]
    dry = "--dry-run" in args
    if not dry and not CFG.get("live", False):
        print("config.yaml has live: false -> paused, nothing to do (use practice mode to test)")
        sys.exit(0)
    now = None
    if "--now" in args:
        now = datetime.strptime(args[args.index("--now") + 1], "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
    try:
        sys.exit(run(now, dry))
    except MetaBlocked as e:                                          # already logged once; email once a day
        print(f"ERROR: {e}")
        sys.exit(1)
    except Exception as e:                                            # noqa: BLE001 — log every failure
        log({"action": "error", "result": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]})
        sys.exit(1)
