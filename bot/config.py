"""Loads settings from config.yaml and secrets from .env (or GitHub Actions secrets)."""
import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"
DATA_DIR = ROOT / "data"
OUTPUT_DIR = ROOT / "output"
ASSETS_DIR = ROOT / "assets"

load_dotenv(ENV_PATH)

with open(ROOT / "config.yaml", encoding="utf-8") as f:
    CFG = yaml.safe_load(f)

SECRET_NAMES = [
    "IG_APP_ID", "IG_APP_SECRET", "IG_ACCESS_TOKEN", "IG_USER_ID",
    "GEMINI_API_KEY", "GROQ_API_KEY", "IG_HANDLE",
]


def secret(name: str, required: bool = True) -> str:
    value = (os.getenv(name) or "").strip().strip('"').strip("'")
    if required and not value:
        raise RuntimeError(f"{name} is empty — fill it in .env")
    return value


def mask(value: str) -> str:
    """Never print a secret; show only its shape."""
    if not value:
        return "(empty)"
    return f"{value[:3]}…({len(value)} chars)"


def save_env_value(name: str, value: str) -> None:
    """Set NAME=value in .env without touching any other line."""
    text = ENV_PATH.read_text(encoding="utf-8") if ENV_PATH.exists() else ""
    line = f"{name}={value}"
    pattern = re.compile(rf"^{re.escape(name)}=.*$", re.MULTILINE)
    text = pattern.sub(line, text) if pattern.search(text) else text.rstrip("\n") + "\n" + line + "\n"
    ENV_PATH.write_text(text, encoding="utf-8")
    os.environ[name] = value
