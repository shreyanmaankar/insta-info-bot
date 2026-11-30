"""Helpers to start a cloud run and read its log from this laptop (needs token 'Actions: Read and write').

  .venv\\Scripts\\python -m bot.cloud run practice "2026-12-01 21:05"   -> start a practice run and wait
  .venv\\Scripts\\python -m bot.cloud last                              -> show the latest run's bot log
"""
import io
import re
import sys
import time
import zipfile

import requests

from bot.config import secret

API = f"https://api.github.com/repos/{secret('GITHUB_REPO')}/actions"
H = {"Authorization": f"Bearer {secret('GITHUB_TOKEN')}", "Accept": "application/vnd.github+json"}


def runs(n=5):
    return requests.get(f"{API}/runs?per_page={n}", headers=H, timeout=30).json()["workflow_runs"]


def start(mode="practice", now="") -> int:
    before = {r["id"] for r in runs(10)}
    r = requests.post(f"{API}/workflows/bot.yml/dispatches", headers=H, timeout=30,
                      json={"ref": "main", "inputs": {"mode": mode, "now": now}})
    if r.status_code != 204:
        raise SystemExit(f"Could not start run: HTTP {r.status_code} {r.text[:200]}")
    for _ in range(30):
        time.sleep(4)
        new = [x for x in runs(10) if x["id"] not in before and x["event"] == "workflow_dispatch"]
        if new:
            return new[0]["id"]
    raise SystemExit("Run did not appear")


def wait(run_id, limit_s=1500):
    t = time.time()
    while time.time() - t < limit_s:
        r = requests.get(f"{API}/runs/{run_id}", headers=H, timeout=30).json()
        if r["status"] == "completed":
            return r["conclusion"]
        time.sleep(15)
    return "timeout"


def bot_log(run_id) -> str:
    z = requests.get(f"{API}/runs/{run_id}/logs", headers=H, timeout=60)
    zf = zipfile.ZipFile(io.BytesIO(z.content))
    name = next((n for n in zf.namelist() if "Run bot" in n), None)
    if not name:
        return "(no bot step log)"
    text = zf.read(name).decode("utf-8", "ignore")
    lines = [re.sub(r"^\S+Z ", "", ln) for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln.strip() and not ln.startswith(("##[", "shell:", "env:", "  ")) or
                     ln.startswith("  study") or ln.startswith("  caption") or re.match(r"\s+\d+ candidate", ln))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:]
    if a and a[0] == "run":
        rid = start(a[1] if len(a) > 1 else "practice", a[2] if len(a) > 2 else "")
        print(f"started run {rid} …")
        print("result:", wait(rid))
        print(bot_log(rid))
    else:
        r = runs(1)[0]
        print(r["id"], r["event"], r["conclusion"])
        print(bot_log(r["id"]))
