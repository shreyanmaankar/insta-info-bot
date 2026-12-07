"""M6 — Instagram publisher (official Instagram Graph API).

Flow:
  1. host images  -> upload JPEGs to the public GitHub repo (branch "media") -> public URLs
  2. containers   -> one container per image (carousel items marked is_carousel_item)
  3. carousel     -> parent CAROUSEL container (only for 2+ images)
  4. wait         -> until Instagram says FINISHED
  5. publish      -> media_publish, then read back the permalink
  6. remember     -> add to data/posted.json (so the same story is never posted twice)

dry_run=True does steps 1-6 on paper only: nothing is uploaded or posted.

Run (practice):  .venv\\Scripts\\python -m bot.publish --dry-run
Run (real test): .venv\\Scripts\\python -m bot.publish --real      (posts the single sample)
"""
from __future__ import annotations

import base64
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

from bot.config import CFG, DATA_DIR, secret

GRAPH = CFG["instagram"]["graph_base"]
TIMEOUT = 60
MAX_CAROUSEL = 10


class PublishError(RuntimeError):
    pass


# ======================================================================= image hosting
def host_images(paths: list[Path], post_id: str, dry_run: bool = False) -> list[str]:
    """Upload images to github.com/<GITHUB_REPO> on branch 'media'; return raw public URLs."""
    repo = secret("GITHUB_REPO", required=not dry_run) or "OWNER/REPO"
    branch = CFG.get("hosting", {}).get("branch", "media")
    urls = []
    for i, p in enumerate(paths, 1):
        rel = f"posts/{post_id}/{i:02}{p.suffix.lower()}"
        urls.append(f"https://raw.githubusercontent.com/{repo}/{branch}/{rel}")
        if dry_run:
            continue
        token = secret("GITHUB_TOKEN")
        api = f"https://api.github.com/repos/{repo}/contents/{rel}"
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        _ensure_branch(repo, branch, headers)
        body = {"message": f"media {post_id} {i:02}", "branch": branch,
                "content": base64.b64encode(p.read_bytes()).decode()}
        r = requests.put(api, headers=headers, json=body, timeout=TIMEOUT)
        if r.status_code not in (200, 201):
            raise PublishError(f"GitHub upload failed (HTTP {r.status_code}): {r.text[:200]}")
    if not dry_run:
        _wait_public(urls)
    return urls


_branch_ok: set = set()


def _ensure_branch(repo: str, branch: str, headers: dict) -> None:
    """Create the 'media' branch (an orphan-free copy of the default branch) if it does not exist."""
    if (repo, branch) in _branch_ok:
        return
    base = f"https://api.github.com/repos/{repo}"
    if requests.get(f"{base}/branches/{branch}", headers=headers, timeout=TIMEOUT).status_code == 200:
        _branch_ok.add((repo, branch))
        return
    info = requests.get(base, headers=headers, timeout=TIMEOUT)
    if info.status_code != 200:
        raise PublishError(f"Cannot open repo {repo} (HTTP {info.status_code}) — check GITHUB_REPO / token")
    default = info.json()["default_branch"]
    sha = requests.get(f"{base}/git/ref/heads/{default}", headers=headers, timeout=TIMEOUT).json()["object"]["sha"]
    r = requests.post(f"{base}/git/refs", headers=headers, json={"ref": f"refs/heads/{branch}", "sha": sha},
                      timeout=TIMEOUT)
    if r.status_code not in (200, 201, 422):
        raise PublishError(f"Could not create branch '{branch}' (HTTP {r.status_code})")
    _branch_ok.add((repo, branch))


def _wait_public(urls: list[str], tries: int = 12) -> None:
    """raw.githubusercontent can take a few seconds to serve a new file."""
    for url in urls:
        for _ in range(tries):
            r = requests.head(url, timeout=30)
            ctype = r.headers.get("content-type", "")
            if r.status_code == 200 and ("image" in ctype or not url.endswith(".jpg")):
                break
            time.sleep(5)
        else:
            raise PublishError(f"Image not publicly reachable yet: {url}")


# ======================================================================= Graph API helpers
def _call(method: str, path: str, **params) -> dict:
    params["access_token"] = secret("IG_ACCESS_TOKEN")
    r = requests.request(method, f"{GRAPH}/{path}", params=params if method == "GET" else None,
                         data=params if method == "POST" else None, timeout=TIMEOUT)
    data = r.json() if r.content else {}
    if r.status_code != 200 or "error" in data:
        err = data.get("error", {})
        raise PublishError(f"Instagram API {path}: {err.get('message', r.text[:200])} "
                           f"(code {err.get('code')}, subcode {err.get('error_subcode')})")
    return data


def publishing_quota() -> dict:
    """How many API posts are left in the rolling 24 h window."""
    ig = secret("IG_USER_ID")
    d = _call("GET", f"{ig}/content_publishing_limit", fields="quota_usage,config")
    row = (d.get("data") or [{}])[0]
    total = row.get("config", {}).get("quota_total", 100)
    used = row.get("quota_usage", 0)
    return {"used": used, "total": total, "left": total - used}


def _container(image_url: str, caption: str | None = None, carousel_item: bool = False,
               alt_text: str | None = None) -> str:
    ig = secret("IG_USER_ID")
    params = {"image_url": image_url}
    if carousel_item:
        params["is_carousel_item"] = "true"
    if caption is not None:
        params["caption"] = caption
    if alt_text:
        params["alt_text"] = alt_text[:1000]
    try:
        return _call("POST", f"{ig}/media", **params)["id"]
    except PublishError as e:
        msg = str(e).lower()
        if alt_text and ("alt_text" in msg or "(code 100" in msg):
            params.pop("alt_text", None)                       # older API versions: no alt text
            return _call("POST", f"{ig}/media", **params)["id"]
        raise


def _wait_ready(container_id: str, timeout_s: int = 300) -> None:
    start = time.time()
    while time.time() - start < timeout_s:
        status = _call("GET", container_id, fields="status_code,status").get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            info = _call("GET", container_id, fields="status")
            raise PublishError(f"Container {container_id} failed: {info.get('status')}")
        time.sleep(4)
    raise PublishError(f"Container {container_id} not ready after {timeout_s}s")


# ======================================================================= main entry
def publish(images: list[Path], caption: str, meta: dict, dry_run: bool = True, alt_text: str = "",
            reel: dict | None = None) -> dict:
    """Publish 1 image (single post), 2-10 images (carousel), or - with reel={"video": Path, "audio": {...}} -
    a Reel whose cover is images[0] and whose music is Instagram's licensed track. Returns a result record."""
    if not images:
        raise PublishError("No images to publish")
    images = images[:MAX_CAROUSEL]
    for p in images:
        if p.suffix.lower() not in (".jpg", ".jpeg"):
            raise PublishError(f"Instagram needs JPEG images: {p.name}")
    if len(caption) > 2200:
        raise PublishError(f"Caption too long ({len(caption)} > 2200)")

    post_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    kind = "reel" if reel else "carousel" if len(images) > 1 else "single"
    audio = (reel or {}).get("audio")
    record = {"post_id": post_id, "kind": kind, "title": meta.get("headline") or meta.get("image_hook", ""),
              "keywords": meta.get("keywords", []), "is_breaking": meta.get("is_breaking", False),
              "post_type": meta.get("post_type", kind), "images": len(images), "dry_run": dry_run,
              "slot_key": meta.get("slot_key"), "story_keywords": meta.get("story_keywords", []),
              "audio": audio}

    urls = host_images([reel["video"], images[0]] if reel else images, post_id, dry_run=dry_run)
    if dry_run:
        record.update({"media_id": None, "permalink": None, "image_urls": urls, "posted_at": time.time()})
        return record

    quota = publishing_quota()
    if quota["left"] < 1:
        raise PublishError(f"Instagram daily API limit reached ({quota['used']}/{quota['total']})")

    if kind == "reel":
        creation_id = _reel_container(urls[0], urls[1], caption, audio)
    elif kind == "single":
        creation_id = _container(urls[0], caption=caption, alt_text=alt_text)
    else:
        children = [_container(u, carousel_item=True) for u in urls]
        for c in children:
            _wait_ready(c)
        ig = secret("IG_USER_ID")
        creation_id = _call("POST", f"{ig}/media", media_type="CAROUSEL", children=",".join(children),
                            caption=caption)["id"]
    _wait_ready(creation_id)
    media_id = _publish_checked(creation_id)
    try:
        permalink = _call("GET", media_id, fields="permalink").get("permalink")
    except PublishError:
        permalink = None
    record.update({"media_id": media_id, "permalink": permalink, "image_urls": urls, "posted_at": time.time()})
    remember(record)
    return record


def _reel_container(video_url: str, cover_url: str, caption: str, audio: dict | None) -> str:
    """REELS container with Instagram's licensed music (if the track is refused, post without music)."""
    ig = secret("IG_USER_ID")
    params = {"media_type": "REELS", "video_url": video_url, "cover_url": cover_url,
              "caption": caption, "share_to_feed": "true"}
    if audio:
        try:
            cid = _call("POST", f"{ig}/media", **params, audio_configuration=json.dumps(
                {"audio_id": audio["audio_id"], "audio_volume": 100, "video_volume": 0}))["id"]
            _wait_ready(cid, timeout_s=600)
            return cid
        except PublishError as e:
            print(f"  publish: music refused ({e}); posting the Reel without music")
            audio.clear()
    cid = _call("POST", f"{ig}/media", **params)["id"]
    _wait_ready(cid, timeout_s=600)
    return cid


def _publish_checked(creation_id: str, tries: int = 3) -> str:
    """media_publish can report an error even though the post went live (seen on 30 Nov 2026).
    After any error: if the container says PUBLISHED, find the new post instead of posting again."""
    ig = secret("IG_USER_ID")
    started = time.time()
    last = None
    for attempt in range(tries):
        try:
            return _call("POST", f"{ig}/media_publish", creation_id=creation_id)["id"]
        except PublishError as e:
            last = e
            time.sleep(10)
            try:
                status = _call("GET", creation_id, fields="status_code").get("status_code")
            except PublishError:
                status = None
            if status == "PUBLISHED" or attempt == tries - 1:
                recent = _call("GET", f"{ig}/media", fields="id,timestamp", limit=3).get("data", [])
                for m in recent:
                    ts = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
                    if ts >= started - 120:
                        print(f"  publish: Instagram reported an error but the post is live ({m['id']})")
                        return m["id"]
            if status == "PUBLISHED":
                break
    raise last or PublishError("media_publish failed")


def remember(record: dict) -> None:
    path = DATA_DIR / "posted.json"
    try:
        posted = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        posted = []
    posted.append(record)
    cutoff = time.time() - 30 * 86400                      # keep 30 days of history
    posted = [p for p in posted if p.get("posted_at", 0) >= cutoff]
    path.write_text(json.dumps(posted, ensure_ascii=False, indent=2), encoding="utf-8")


# ======================================================================= CLI
if __name__ == "__main__":
    import sys
    from bot.caption import final_caption, roundup_caption
    from bot.config import OUTPUT_DIR
    from bot.render import build_post
    sys.stdout.reconfigure(encoding="utf-8")
    real = "--real" in sys.argv
    posts = json.loads((DATA_DIR / "latest_posts.json").read_text(encoding="utf-8"))
    root = OUTPUT_DIR / "publish_test"

    jobs = [("single", posts[0])] if real else [("single", posts[0]), ("deep_dive", posts[1]), ("roundup", None)]
    for kind, post in jobs:
        built = build_post(post, kind, root / kind, others=posts[:5] if kind == "roundup" else None)
        if kind == "roundup":
            caption = roundup_caption(posts[:5], built["credits"])
            meta = {"headline": "Daily roundup", "keywords": [], "post_type": "roundup"}
        else:
            caption = final_caption(post, built["credits"])
            meta = {**post, "post_type": kind}
        res = publish(built["images"], caption, meta, dry_run=not real, alt_text=(post or {}).get("alt_text", ""))
        print("=" * 70)
        print(f"{'REAL POST' if real else 'PRACTICE'} [{kind}] {len(built['images'])} image(s), caption {len(caption)} chars")
        print(f"  first image URL: {res['image_urls'][0]}")
        if real:
            print(f"  ✓ Published: {res['permalink']}")
        else:
            print("  caption preview:\n    " + caption[:300].replace("\n", "\n    ") + " …")
    if not real:
        print("\nPractice run OK — nothing was uploaded or posted.")
