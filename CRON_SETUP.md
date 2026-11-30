# Exact 15-minute runs with cron-job.org (free)

GitHub's own timer often runs only ~hourly. cron-job.org presses GitHub's "Run workflow" button for us
every 15 minutes, so breaking news goes out within ~15 min and slots post on time.
GitHub's own timer stays on as a backup.

## 1. Make a small GitHub token just for this (2 min)
GitHub → profile picture → **Settings → Developer settings → Personal access tokens → Fine-grained tokens
→ Generate new token**
- Name: `cron-job-trigger`
- Expiration: 1 year (set a reminder to renew)
- Repository access: **Only select repositories → insta-info-bot**
- Repository permissions: **Actions → Read and write** (nothing else)
- **Generate token** → copy it (shown once). Do not paste it in chat.

This token can only start/stop runs of this one repo — it cannot read your secrets or change code.

## 2. Create the cron job (3 min)
cron-job.org → sign up (free) → **Create cronjob**

**COMMON tab**
- Title: `insta-bot every 15 min`
- URL: `https://api.github.com/repos/shreyanmaankar/insta-info-bot/actions/workflows/bot.yml/dispatches`
- Execution schedule: **Every 15 minutes**
- Enable job: ✅

**ADVANCED tab**
- Request method: **POST**
- Headers (add 4):
  | Key | Value |
  |---|---|
  | `Authorization` | `Bearer <paste the token from step 1>` |
  | `Accept` | `application/vnd.github+json` |
  | `X-GitHub-Api-Version` | `2022-11-28` |
  | `Content-Type` | `application/json` |
- Request body:
  ```json
  {"ref":"main","inputs":{"mode":"real","now":""}}
  ```
- Treat redirects… / timeout: leave defaults.
- Notifications: ✅ "Notify me when execution fails" (emails you if GitHub stops accepting it, e.g. expired token).

**Save**, then press **Test run** — a good result is status **204 No Content**.

## Notes
- `"mode":"real"` is required: without it the run is practice-only.
- Runs never overlap: if one is still busy, the next waits (GitHub `concurrency`).
- To pause everything: disable the cron job **and** set `live: false` in config.yaml.
- When the token expires, cron-job.org emails you; make a new token and update the Authorization header.
