"""Mood-matched music from Instagram's own licensed library (Instagram Audio API, Reels only).

The caption writer gives each story a `music_mood`; we search Instagram's library with words for that
mood, prefer instrumentals (news-friendly, no lyrics clashing with the story) and avoid repeating a
track used in the last 20 posts. Instagram attaches the track itself — no audio files are downloaded.
"""
from __future__ import annotations

import random

import requests

from bot.config import CFG, secret

GRAPH = CFG["instagram"]["graph_base"]
API_VERSION = "v22.0"

MOODS = {   # mood -> search words that return fitting library tracks
    "dramatic": ["dramatic", "epic", "cinematic"],
    "suspense": ["suspense", "tension", "mystery"],
    "inspiring": ["inspiring", "uplifting", "motivational"],
    "upbeat": ["upbeat", "positive", "happy"],
    "calm": ["calm", "ambient", "soft piano"],
    "emotional": ["emotional", "sad piano", "reflective"],
    "energetic": ["energetic", "sports", "power"],
    "tech": ["technology", "electronic", "future"],
    "news": ["news", "corporate", "documentary"],
}
DEFAULT_MOOD = "news"
# sensible fallback by story category when the AI gives no mood
CATEGORY_MOOD = {"economy": "upbeat", "business": "news", "tech": "tech", "science": "inspiring",
                 "world": "dramatic", "india": "news", "sports": "energetic", "health": "calm",
                 "environment": "emotional"}


def _search(query: str) -> list[dict]:
    r = requests.get(f"{GRAPH}/{API_VERSION}/ig_audio", timeout=30, params={
        "audio_type": "music", "user_id": secret("IG_USER_ID"), "search_query": query,
        "access_token": secret("IG_ACCESS_TOKEN")})
    if r.status_code != 200:
        return []
    return r.json().get("audio", [])


def pick_track(mood: str | None, category: str | None = None, recent_ids: set | None = None) -> dict | None:
    """Returns {"audio_id", "title", "artist", "mood"} or None (then the Reel just has no music)."""
    mood = (mood or "").lower().strip()
    if mood not in MOODS:
        mood = CATEGORY_MOOD.get((category or "").lower(), DEFAULT_MOOD)
    recent_ids = recent_ids or set()
    pool = []
    for q in MOODS[mood]:
        try:
            pool += _search(q)
        except requests.RequestException:
            continue
    seen, tracks = set(), []
    for a in pool:
        aid = str(a.get("audio_id"))
        if aid in seen or aid in recent_ids or (a.get("duration_in_ms") or 0) < 15000:
            continue
        seen.add(aid)
        tracks.append(a)
    if not tracks:
        return None
    instrumental = [a for a in tracks if "instrumental" in (a.get("title") or "").lower()]
    choice = random.choice((instrumental or tracks)[:6])
    return {"audio_id": str(choice["audio_id"]), "title": choice.get("title"),
            "artist": choice.get("display_artist"), "mood": mood}


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    for m in ["dramatic", "inspiring", "emotional", "tech", None]:
        t = pick_track(m, category="economy")
        print(f"{str(m):10} -> {t['title']} – {t['artist']}  [{t['mood']}]" if t else f"{m}: none")
