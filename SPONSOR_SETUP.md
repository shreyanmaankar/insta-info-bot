# M10 setup — promotions & sponsored posts (≈10 minutes)

> **Status: parked for the future.** Built and tested; switched off with `sponsored: enabled: false`
> in config.yaml. Promotions can be for **anything** — shops, restaurants, brands, products, events,
> apps/websites, courses, services. To start: follow the steps below, then set `enabled: true`.

## 1. Create the Google Form
forms.google.com → **Blank form** → title: **Promote with @all.info.for.all**

Add these questions **in this order** (the bot finds them by their words, so keep the titles):

| # | Question title | Type | Required |
|---|---|---|---|
| 1 | Business / brand / event name | Short answer | ✅ |
| 2 | What is it? | Dropdown: Shop · Restaurant & food · Sweets & snacks · Clothes & fashion · Brand / product · Event · App / website · Course / education · Service · Other | ✅ |
| 3 | Area / locality (leave empty if online / all-India) | Short answer | |
| 4 | City (leave empty if online / all-India) | Short answer | |
| 5 | Full address | Short answer | |
| 6 | Google Maps link | Short answer | |
| 7 | What's special? (2–4 lines: signature items, what makes you different) | Paragraph | ✅ |
| 8 | Prices / offer | Short answer | |
| 9 | Opening date | Date | |
| 10 | Timings | Short answer | |
| 11 | Shop Instagram handle | Short answer | |
| 12 | Photo links (1–4 links, one per line — Google Drive set to "Anyone with the link", or your website) | Paragraph | ✅ |
| 13 | I own these photos and allow All Info For All to use them | Checkboxes: "Yes" | ✅ |
| 14 | Request type | Multiple choice: Paid promotion · Free "Local find" feature request | ✅ |
| 15 | Your name | Short answer | ✅ |
| 16 | Phone / WhatsApp | Short answer | ✅ |
| 17 | Email | Short answer | |

Settings → Responses → **do not** require sign-in (so any shop owner can fill it).

## 2. Connect it to a Google Sheet (keeps contacts private)
1. Form → **Responses** tab → **Link to Sheets** → create a new sheet.
2. In that sheet, add a new tab named **public** and put this in cell **A1**:
   ```
   =QUERY('Form Responses 1'!A:O, "select *", 1)
   ```
   This copies only columns A–O (timestamp … request type). **Your name / phone / email (P–R) are NOT copied.**
3. **File → Share → Publish to web** → choose the **public** tab → **Comma-separated values (.csv)** → **Publish** → copy the link.

## 3. Give the link to the bot
Put it in `.env` as `SPONSOR_SHEET_CSV=<the link>` and tell Claude — it uploads it as a GitHub secret.
(Or add it yourself: repo → Settings → Secrets and variables → Actions → New secret `SPONSOR_SHEET_CSV`.)

## 4. Share the form
Put the form link in your bio's link (or Linktree) next to your collab email.

## How approval works
- Within ~15 min of a form entry, the bot opens a GitHub Issue **"[Sponsored draft] Shop — Area"** with the
  preview image + exact caption. GitHub emails you (and the GitHub app notifies you).
- Add the label **approved** → posts in the next single-post slot (max 1 sponsored post per day).
- Add the label **rejected** → dropped.
- After posting, the issue gets the Instagram link and closes. For paid posts, open the post in Instagram →
  **Edit → Advanced settings → Add paid partnership label**.

## Rules the bot follows
- Paid posts: caption starts "Paid partnership with <shop> #ad" + "PAID PARTNERSHIP" pill on the image.
- Free features: "LOCAL FIND" pill, "not a paid post".
- Captions use ONLY what the shop wrote (no invented "best in city", prices, or health claims).
- Only the shop's own photos (they confirm rights in question 13).
- Record of every request/decision/post: `data/sponsored.json`. Note the amount you were paid in your own
  records for invoices and income tax.

> Note: the repo is public, so draft issues (shop name, preview, caption) are public before posting.
> Contact details never appear there.
