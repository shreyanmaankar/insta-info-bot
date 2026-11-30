"""Copy the keys from .env into the GitHub repo's encrypted Actions secrets (values are never printed).

Needs the GitHub token to have:  Repository permissions -> Secrets: Read and write.
Run:  .venv\\Scripts\\python -m bot.deploy_secrets          (check only)
      .venv\\Scripts\\python -m bot.deploy_secrets --upload
"""
import base64
import sys

import requests

from bot.config import mask, secret

NAMES = ["IG_APP_ID", "IG_APP_SECRET", "IG_ACCESS_TOKEN", "IG_USER_ID", "IG_HANDLE",
         "GEMINI_API_KEY", "GROQ_API_KEY"]


def main(upload: bool) -> int:
    repo, token = secret("GITHUB_REPO"), secret("GITHUB_TOKEN")
    api = f"https://api.github.com/repos/{repo}/actions/secrets"
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    r = requests.get(f"{api}/public-key", headers=h, timeout=30)
    if r.status_code != 200:
        print(f"[FAIL] token cannot manage secrets (HTTP {r.status_code}). "
              "Add 'Secrets: Read and write' to the GitHub token.")
        return 1
    print(f"[ OK ] token can manage secrets on {repo}")
    if not upload:
        return 0
    from nacl import encoding, public
    key = r.json()
    box = public.SealedBox(public.PublicKey(key["key"].encode(), encoding.Base64Encoder()))
    for name in NAMES:
        value = secret(name)
        enc = base64.b64encode(box.encrypt(value.encode())).decode()
        r = requests.put(f"{api}/{name}", headers=h, json={"encrypted_value": enc, "key_id": key["key_id"]},
                         timeout=30)
        ok = r.status_code in (201, 204)
        print(f"[{' OK ' if ok else 'FAIL'}] {name} {mask(value) if name != 'IG_HANDLE' else value}")
        if not ok:
            return 1
    listed = requests.get(api, headers=h, timeout=30).json().get("secrets", [])
    print(f"Secrets now stored on GitHub: {', '.join(s['name'] for s in listed)}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main("--upload" in sys.argv))
