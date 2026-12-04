"""Persistent app settings (API keys, defaults) and project paths."""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # the ClipMaster folder
DATA = ROOT / ".clipmaster"                             # private app data
SETTINGS_FILE = DATA / "settings.json"
COOKIES_FILE = ROOT / "cookies.txt"                     # YouTube login, used automatically
BROWSER_PROFILE = DATA / "youtube_login_profile"        # sign-in window's own browser profile

DEFAULTS = {
    "provider": "auto",              # auto | gemini | claude | heuristic
    "gemini_api_key": "",
    "gemini_model": "gemini-flash-latest",
    "anthropic_api_key": "",
    "claude_model": "claude-sonnet-5-5",
    "whisper_model": "base",
    "output_dir": str(ROOT / "output"),
    "watermark_on": False,
    "wm_transparency": 95,
    "ad_tag": False,
}
WATERMARK_FILE = DATA / "watermark.png"   # last logo used, remembered between sessions
ENV_FILE = ROOT / ".env"                    # optional: keys as KEY=value lines (see .env.example)


def _load_env_file(path: Path = ENV_FILE) -> None:
    """Read .env into the environment. Real environment variables are never overwritten."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip().removeprefix("export ").strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        if key and value:
            os.environ.setdefault(key, value)


_load_env_file()


def load() -> dict:
    s = dict(DEFAULTS)
    try:
        s.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
    except Exception:
        pass
    # a key saved in the app's Settings tab wins; otherwise .env or the environment
    s["gemini_api_key"] = (s["gemini_api_key"] or os.environ.get("GEMINI_API_KEY")
                           or os.environ.get("GOOGLE_API_KEY") or "")
    s["anthropic_api_key"] = s["anthropic_api_key"] or os.environ.get("ANTHROPIC_API_KEY") or ""
    return s


def save(**changes) -> dict:
    DATA.mkdir(parents=True, exist_ok=True)
    try:
        cur = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        cur = {}
    cur.update({k: v for k, v in changes.items() if k in DEFAULTS})
    SETTINGS_FILE.write_text(json.dumps(cur, indent=2), encoding="utf-8")
    return load()

