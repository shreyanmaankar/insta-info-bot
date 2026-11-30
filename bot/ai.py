"""Shared free-AI client: tries each Gemini model, then each Groq model.

    from bot.ai import ask_json
    data = ask_json("...prompt...")
"""
from __future__ import annotations

import json
import re
import time

import requests

from bot.config import CFG, secret

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
RETRY_CODES = {408, 429, 500, 502, 503, 504}

# Remember models that were busy so the next call skips them for a while.
_cooldown: dict[str, float] = {}
COOLDOWN_SECONDS = 60          # free tiers limit requests per MINUTE, so a short pause is enough
WAIT_ROUNDS = 3                # if every model is busy: wait and retry the whole chain this many times
WAIT_SECONDS = 45
last_model_used = ""


class AIError(RuntimeError):
    pass


def _cooling(model: str) -> bool:
    return _cooldown.get(model, 0) > time.time()


def _gemini(model: str, prompt: str, system: str, as_json: bool, temperature: float) -> str:
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature},
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if as_json:
        body["generationConfig"]["responseMimeType"] = "application/json"
    r = requests.post(f"{GEMINI_BASE}/{model}:generateContent",
                      headers={"x-goog-api-key": secret("GEMINI_API_KEY")}, json=body, timeout=90)
    if r.status_code != 200:
        raise _HTTP(r.status_code, r.text[:200])
    cand = r.json().get("candidates", [{}])[0]
    parts = cand.get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text:
        raise _HTTP(500, f"empty answer (finishReason={cand.get('finishReason')})")
    return text


def _groq(model: str, prompt: str, system: str, as_json: bool, temperature: float) -> str:
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": prompt}]
    body = {"model": model, "messages": msgs, "temperature": temperature}
    if as_json:
        body["response_format"] = {"type": "json_object"}
    r = requests.post(GROQ_URL, headers={"Authorization": f"Bearer {secret('GROQ_API_KEY')}"},
                      json=body, timeout=90)
    if r.status_code != 200:
        raise _HTTP(r.status_code, r.text[:200])
    return r.json()["choices"][0]["message"]["content"] or ""


class _HTTP(Exception):
    def __init__(self, code, msg):
        super().__init__(f"HTTP {code}: {msg}")
        self.code = code


def ask(prompt: str, system: str = "", as_json: bool = False, temperature: float = 0.4) -> str:
    """Return the model's text answer, trying every free model; if all are busy, wait and try again."""
    errors: list[str] = []
    for round_ in range(WAIT_ROUNDS + 1):
        text = _ask_once(prompt, system, as_json, temperature, errors)
        if text is not None:
            return text
        if round_ < WAIT_ROUNDS:
            print(f"  ai: all free models busy, waiting {WAIT_SECONDS}s (try {round_ + 2}/{WAIT_ROUNDS + 1})")
            time.sleep(WAIT_SECONDS)
            _cooldown.clear()
    raise AIError("All free AI models failed:\n  " + "\n  ".join(errors[-6:]))


def _ask_once(prompt, system, as_json, temperature, errors):
    global last_model_used
    chain = [("gemini", m) for m in CFG["ai"]["gemini_models"]] + [("groq", m) for m in CFG["ai"]["groq_models"]]
    for provider, model in chain:
        if _cooling(model):
            continue
        fn = _gemini if provider == "gemini" else _groq
        try:
            text = fn(model, prompt, system, as_json, temperature)
            last_model_used = model
            return text
        except _HTTP as e:
            errors.append(f"{model}: {e}")
            if e.code in RETRY_CODES:
                _cooldown[model] = time.time() + COOLDOWN_SECONDS
            continue
        except requests.RequestException as e:
            errors.append(f"{model}: {type(e).__name__}")
            _cooldown[model] = time.time() + COOLDOWN_SECONDS
    return None


def _extract_json(text: str):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"(\{.*\}|\[.*\])", text, re.DOTALL)
        if m:
            return json.loads(m.group(1))
        raise


def ask_json(prompt: str, system: str = "", temperature: float = 0.3, tries: int = 2):
    """Like ask(), but returns parsed JSON (retries once if the answer isn't valid JSON)."""
    last = None
    for _ in range(tries):
        text = ask(prompt, system, as_json=True, temperature=temperature)
        try:
            return _extract_json(text)
        except (json.JSONDecodeError, ValueError) as e:
            last = e
            prompt += "\n\nIMPORTANT: answer with valid JSON only."
    raise AIError(f"AI did not return valid JSON: {last}")
