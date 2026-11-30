"""M1 health check: verifies every key in .env works, without ever printing a key.

Run:  .venv\\Scripts\\python -m bot.check_keys
"""
import sys

import requests

from bot.config import CFG, SECRET_NAMES, mask, save_env_value, secret

OK, BAD, WARN = "[ OK ]", "[FAIL]", "[WARN]"
TIMEOUT = 30
results = []


def report(status, name, detail):
    results.append(status)
    print(f"{status} {name}: {detail}")


# ---------- 1. .env presence ----------
def check_presence():
    for name in SECRET_NAMES:
        val = secret(name, required=False)
        if name == "IG_USER_ID" and not val:
            print(f"{WARN} {name}: empty — will try to find it automatically")
        elif not val or val == "@":
            report(BAD, name, "empty in .env")
        else:
            print(f"{OK} {name}: present {mask(val) if name != 'IG_HANDLE' else val}")


# ---------- 2. Gemini ----------
def check_gemini():
    key = secret("GEMINI_API_KEY", required=False)
    if not key:
        return
    base = "https://generativelanguage.googleapis.com/v1beta"
    headers = {"x-goog-api-key": key}
    r = requests.get(f"{base}/models", headers=headers, params={"pageSize": 200}, timeout=TIMEOUT)
    if r.status_code != 200:
        report(BAD, "Gemini", f"key rejected (HTTP {r.status_code}): {r.json().get('error', {}).get('message', '')[:150]}")
        return
    names = [m["name"].split("/", 1)[1] for m in r.json().get("models", [])
             if "generateContent" in m.get("supportedGenerationMethods", [])]
    models = [m for m in CFG["ai"]["gemini_models"] if m in names]
    if not models:
        report(BAD, "Gemini", "key works but none of the configured models are available")
        return
    body = {"contents": [{"parts": [{"text": "Reply with exactly: OK"}]}]}
    busy = []
    for model in models:
        try:
            r = requests.post(f"{base}/models/{model}:generateContent", headers=headers, json=body, timeout=60)
        except requests.Timeout:
            busy.append(f"{model}=503")  # treat a hang like "busy"
            continue
        if r.status_code == 200:
            report(OK, "Gemini", f"working with model '{model}'" + (f" (busy: {', '.join(busy)})" if busy else ""))
            return
        busy.append(f"{model}={r.status_code}")
    if all(b.endswith(("=503", "=429")) for b in busy):
        report(WARN, "Gemini", f"key is valid but all models busy right now ({', '.join(busy)}); Groq will cover")
    else:
        report(BAD, "Gemini", f"all models failed: {', '.join(busy)}")


# ---------- 3. Groq ----------
def check_groq():
    key = secret("GROQ_API_KEY", required=False)
    if not key:
        return
    headers = {"Authorization": f"Bearer {key}"}
    r = requests.get("https://api.groq.com/openai/v1/models", headers=headers, timeout=TIMEOUT)
    if r.status_code != 200:
        report(BAD, "Groq", f"key rejected (HTTP {r.status_code})")
        return
    ids = [m["id"] for m in r.json().get("data", [])]
    model = next((m for m in CFG["ai"]["groq_models"] if m in ids), None)
    if not model:
        report(BAD, "Groq", f"none of the configured models are available. Available: {', '.join(ids)}")
        return
    body = {"model": model, "messages": [{"role": "user", "content": "Reply with exactly: OK"}], "max_tokens": 5}
    r = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=body, timeout=TIMEOUT)
    if r.status_code == 200:
        report(OK, "Groq", f"working with model '{model}'")
    else:
        report(BAD, "Groq", f"model '{model}' failed (HTTP {r.status_code})")


# ---------- 4. Instagram ----------
def find_ig_user_id(token, app_id, app_secret, base):
    """Ask Meta which Instagram account this token is allowed to publish to."""
    r = requests.get(f"{base}/debug_token",
                     params={"input_token": token, "access_token": f"{app_id}|{app_secret}"},
                     timeout=TIMEOUT)
    data = r.json().get("data", {}) if r.status_code == 200 else {}
    if r.status_code != 200:
        msg = r.json().get("error", {}).get("message", "")[:200]
        report(BAD, "Instagram token", f"Meta could not read the token (HTTP {r.status_code}): {msg}")
        return None, data
    if not data.get("is_valid"):
        report(BAD, "Instagram token", f"token is NOT valid: {data.get('error', {}).get('message', 'unknown reason')}")
        return None, data
    expires = data.get("expires_at", 0)
    print(f"{OK} Instagram token: valid, type={data.get('type')}, "
          f"expires={'never' if not expires else expires}")
    scopes = data.get("scopes", [])
    publish = [s for s in scopes if "content_publish" in s]
    if publish:
        print(f"{OK} Publish permission: {', '.join(publish)}")
    else:
        report(BAD, "Publish permission", f"missing. Token has: {', '.join(scopes) or 'none'}")
    for g in data.get("granular_scopes", []):
        if "content_publish" in g.get("scope", "") and g.get("target_ids"):
            return g["target_ids"][0], data
    # Unified login system-user tokens: the account is listed as an assigned asset.
    r = requests.get(f"{base}/me/assigned_instagram_accounts",
                     params={"fields": "id,username", "access_token": token}, timeout=TIMEOUT)
    accounts = r.json().get("data", []) if r.status_code == 200 else []
    handle = secret("IG_HANDLE", required=False).lstrip("@").lower()
    match = next((a for a in accounts if a.get("username", "").lower() == handle), accounts[0] if accounts else None)
    return (match["id"] if match else None), data


def check_instagram():
    token = secret("IG_ACCESS_TOKEN", required=False)
    app_id = secret("IG_APP_ID", required=False)
    app_secret = secret("IG_APP_SECRET", required=False)
    if not (token and app_id and app_secret):
        return
    base = CFG["instagram"]["graph_base"]
    ig_id = secret("IG_USER_ID", required=False)

    found_id, _ = find_ig_user_id(token, app_id, app_secret, base)
    if not ig_id and found_id:
        ig_id = found_id
        save_env_value("IG_USER_ID", ig_id)
        print(f"{OK} IG_USER_ID: found automatically and saved to .env")

    if not ig_id:
        report(BAD, "IG_USER_ID", "could not find it automatically — we'll look it up together")
        return

    r = requests.get(f"{base}/{ig_id}", params={"fields": "username,followers_count,media_count",
                                               "access_token": token}, timeout=TIMEOUT)
    if r.status_code == 200:
        d = r.json()
        report(OK, "Instagram account", f"@{d.get('username')} — {d.get('followers_count', '?')} followers, "
                                       f"{d.get('media_count', '?')} posts")
        handle = secret("IG_HANDLE", required=False).lstrip("@").lower()
        if handle and d.get("username", "").lower() != handle:
            print(f"{WARN} IG_HANDLE in .env (@{handle}) differs from the linked account (@{d.get('username')})")
    else:
        msg = r.json().get("error", {}).get("message", "")[:200]
        report(BAD, "Instagram account", f"could not read account (HTTP {r.status_code}): {msg}")


if __name__ == "__main__":
    print("=== Insta Info Bot: key check ===")
    for step in (check_presence, check_gemini, check_groq, check_instagram):
        try:
            step()
        except requests.RequestException as e:
            report(BAD, step.__name__, f"network error: {type(e).__name__}")
    print("=================================")
    if BAD in results:
        print("Some checks failed — see [FAIL] lines above.")
        sys.exit(1)
    print("All keys work. M1 ready.")
