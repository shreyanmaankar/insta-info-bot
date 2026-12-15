"""Stories for the IMPORTANT posts only, plus a to-do list that says which Highlight each one belongs in.

The Instagram API can publish a Story but cannot add it to a Highlight - that part is manual.
So every Story is also written to data/STORIES.md as:  time | headline | "-> add to: INDIA" | link.
"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from zoneinfo import ZoneInfo

from bot.config import CFG, DATA_DIR, secret

TZ = ZoneInfo(CFG["schedule"]["timezone"])

LOG_JSON = DATA_DIR / "stories.json"
LOG_MD = DATA_DIR / "STORIES.md"

# category -> highlight name (the six covers). Deep dives go to EXPLAINED.
HIGHLIGHT_BY_CATEGORY = {"india": "INDIA", "tech": "TECH", "science": "TECH", "economy": "MONEY", "business": "MONEY",
                         "world": "WORLD", "environment": "WORLD", "health": "EXPLAINED", "sports": "WORLD"}


def highlight_for(meta: dict) -> str:
    if meta.get("post_type") == "deep_dive":
        return "EXPLAINED"
    return HIGHLIGHT_BY_CATEGORY.get((meta.get("category") or "").lower(), "WORLD")


def is_important(meta: dict) -> bool:
    """Breaking news, or a very high-worth story (worth 9+), or a deep dive that is also strong (8+)."""
    worth = int(meta.get("worth") or 0)
    return bool(meta.get("is_breaking")) or worth >= 9 or (meta.get("post_type") == "deep_dive" and worth >= 8)


def _load() -> list[dict]:
    try:
        return json.loads(LOG_JSON.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def _stories_today() -> int:
    today = datetime.now(TZ).date().isoformat()
    return sum(1 for s in _load() if s.get("day") == today)


def _write_md(items: list[dict]) -> None:
    lines = ["# Stories to put in Highlights\n",
             "The bot posts a Story only for important news. Instagram's API cannot add Stories to Highlights, so do it by hand:",
             "open your Story (profile picture -> or Archive), tap **Highlight**, choose the one shown below.\n",
             "| Posted (IST) | Add to Highlight | Story |", "|---|---|---|"]
    for s in reversed(items[-40:]):
        lines.append(f"| {s['at']} | **{s['highlight']}** | {s['title'][:90]} |")
    LOG_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def maybe_post_story(meta: dict, dry_run: bool = False) -> dict | None:
    """Post the 9:16 hook image as a Story if the post is important (max N a day). Never raises."""
    cfg = CFG.get("stories", {})
    img = meta.get("reel_image")
    if not cfg.get("enabled", False) or not img or meta.get("post_type") == "roundup" or not is_important(meta):
        return None
    if _stories_today() >= cfg.get("max_per_day", 3):
        print("  story: skipped (daily story limit reached)")
        return None
    hl = highlight_for(meta)
    title = meta.get("headline") or meta.get("image_hook", "")
    if dry_run:
        print(f"  story: would post -> add to highlight {hl}")
        return {"highlight": hl}
    try:
        from bot.publish import _call, _publish_checked, _wait_ready, host_images
        sid = "story-" + datetime.now(TZ).strftime("%Y%m%d-%H%M%S")
        url = host_images([Path(img)], sid)[0]
        cid = _call("POST", f"{secret('IG_USER_ID')}/media", media_type="STORIES", image_url=url)["id"]
        _wait_ready(cid)
        media_id = _publish_checked(cid)
    except Exception as e:                                    # noqa: BLE001 - a Story must never break the real post
        print(f"  story: failed ({type(e).__name__}: {e})")
        return None
    now = datetime.now(TZ)
    rec = {"at": now.strftime("%d %b %H:%M"), "day": now.date().isoformat(), "title": title, "highlight": hl,
           "media_id": media_id, "ts": time.time()}
    items = _load() + [rec]
    LOG_JSON.write_text(json.dumps(items[-100:], ensure_ascii=False, indent=1), encoding="utf-8")
    _write_md(items)
    print(f"  story: posted -> add to highlight {hl}")
    return rec
