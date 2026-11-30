# All Info For All — Instagram news bot

Finds trending news 24/7, studies it from real articles, writes a beginner-friendly caption
and a saffron-branded post, and publishes it to Instagram — running on GitHub Actions.

- **Every 15 min:** breaking news → single post (max 2/hour, 20/day)
- **Every 3 h (IST 00, 03 … 21):** single post · 09:00 & 15:00 deep-dive carousel · 21:00 24-hour roundup
- **Free only:** Gemini / Groq free tiers, free news feeds, free-licence photos (credited in captions)

See [PLAN.md](PLAN.md) for the full design. Settings: [config.yaml](config.yaml).

## Run by hand
Actions tab → **insta-bot** → **Run workflow** → `practice` (posts nothing) or `real`.

## Credits
Fonts: Poppins, Bebas Neue, Anton (SIL Open Font License). Emoji: Noto Emoji (Apache 2.0).
Photos: Wikimedia Commons / Openverse contributors, credited in each post caption.
