# Insta Info Bot — Plan & Milestones

An automated Instagram page that finds trending news 24/7, studies it, writes a
beginner-friendly caption with a strong hook, renders a **saffron-themed** post image,
and publishes it.

Reference style: @worldinlast24hrs, @marketinginsiders.in, @dailybrewindia, @technology

---

## 1. Posting rules

| Rule | Behaviour |
|---|---|
| Breaking / trending news | Posted any time, as soon as it's detected (watcher runs every 15 min) |
| No news | One post per slot at **00:00, 03:00, 06:00, 09:00, 12:00, 15:00, 18:00, 21:00 IST** |
| Slot skip | A slot is skipped if a breaking post went out in the previous 60 min (avoids double posting) |
| Safety cap | Max ~2 breaking posts per hour, ~20 posts per day (protects account from spam flags) |
| Duplicates | Never post the same story twice (topic fingerprint stored in `data/posted.json`) |

## 2. Brand

- **Brand colour: saffron `#FF9933` (fixed, never varies)** — every highlighted word, ring, pill and arrow.
  Only neutral black/white besides it.
- Post size: 1080 × 1350 (4:5 portrait).
- Style (like the reference pages): free-licence photo → black fade → ALL-CAPS Bebas Neue headline,
  key words in saffron → "Explanation below 👇" in small letters. Circle insets with a saffron ring.
- Post types: **single** (breaking + most slots), **24-hour roundup carousel** (21:00 IST),
  **deep-dive carousel** (09:00 & 15:00 IST: hook + What happened / Key numbers / Why it matters / What's next).
- Photos: Wikimedia Commons / Openverse / Pexels — free licences only, credited in the caption.

## 3. Free stack (no paid credits)

| Job | Tool | Cost / limit |
|---|---|---|
| Trend gathering | Google Trends RSS, Google News RSS, Reddit, Hacker News, news-site RSS | Free, no key |
| Study + caption writing | **Gemini API free tier** (Google AI Studio key), fallback **Groq free tier** | Free, rate-limited but far above our ~20 posts/day |
| Post image | Rendered by code (Python + Pillow) on a saffron template | Free, unlimited, text always spelled correctly |
| Optional AI background art | Gemini image model on free tier / Pollinations.ai | Free, used only as decoration |
| Image hosting | Public GitHub repo (raw URL) or Cloudinary free | Free |
| Publishing | **Instagram Graph API** (official) | Free; 100 API posts / 24 h limit |
| Running 24/7 | **GitHub Actions** cron on a public repo | Free, unlimited minutes for public repos |

### Honest notes
- **No AI is truly "unlimited".** Every free tier has rate limits. Our volume
  (≈20 posts/day × 3–4 AI calls) fits comfortably, and a second free provider is a fallback.
- **Google AI Pro (student)** boosts the *Gemini app*, not the *Gemini API*. An automated bot
  can't use the app's image generations. So the bot renders images itself; you can still use
  your Pro plan manually to make a logo / highlight covers / special posts.
- The headline on the image is drawn by code, not by AI — AI image models often misspell text.
- Only the **official** Instagram API is used. Unofficial "login bots" get accounts banned.

## 4. Architecture

```
insta-info-bot/
├─ config.yaml            # brand colours, slots, sources, caps
├─ bot/
│  ├─ trends.py           # M2 gather + score + breaking detection
│  ├─ research.py         # M3 read articles, extract facts
│  ├─ caption.py          # M4 hook + beginner explanation + hashtags
│  ├─ render.py           # M5 saffron post image
│  ├─ publish.py          # M6 host image + Instagram Graph API
│  └─ main.py             # M7 decides: breaking post / slot post / nothing
├─ assets/fonts, assets/logo
├─ data/posted.json       # history for de-duplication
└─ .github/workflows/     # M8 cron jobs
```

## 5. Milestones

| # | Milestone | Output / done when |
|---|---|---|
| **M0** | **Accounts & keys** (you do this, I guide step by step) | IG Professional account, Meta developer app using "API setup with Unified login" (business portfolio required, no Facebook Page) + system-user token with `instagram_content_publish`, Gemini API key, Groq key, GitHub account — all saved in `.env` |
| **M1** | **Project skeleton** | Folder structure, `config.yaml` (saffron, IST slots), Python env, secrets in `.env` |
| **M2** | **Trend gatherer** | Pulls all free sources, clusters same story, scores it, flags "breaking", skips already-posted |
| **M3** | **Study / research** | Reads 2–4 source articles per topic, produces a verified fact sheet (what, why it matters, numbers, source) |
| **M4** | **Caption writer** | Strong hook line → simple explanation → "why it matters to you" → hashtags; style tuned to the reference pages |
| **M5** | **Post image generator** | 1080×1350 saffron image with big hook + "Explanation below 👇"; preview samples you approve |
| **M6** | **Instagram publisher** | Dry-run mode, then a real test post via Graph API |
| **M7** | **Scheduler brain** | Breaking-vs-slot logic, caps, de-dupe; full end-to-end run locally |
| **M8** | **Deploy 24/7** | GitHub Actions: watcher every 15 min + slot job; token auto-refresh; failure alerts |
| **M9** | **Polish (optional)** | Carousel posts, story reposts, daily stats log |

GitHub Actions cron (UTC) for IST slots: `30 0,3,6,9,12,15,18,21 * * *`
(IST = UTC + 5:30, so 00:00 IST = 18:30 UTC). GitHub cron can start a few minutes late.
