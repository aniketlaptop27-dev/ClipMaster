"""Sign in to YouTube once, and remember it.

`sign_in()` opens a real browser window (your installed Chrome or Edge) on Google's own
sign-in page. You log in normally — password, 2-step verification, everything happens
on Google's page; ClipMaster never sees your password. When YouTube shows you as
signed in, ClipMaster saves the YouTube session cookies to cookies.txt, which every
download then uses automatically (that's what unlocks age-restricted videos).

`from_browser()` is the fallback: copy the YouTube login from a browser you already use.
"""
from __future__ import annotations

import shutil
import time
from datetime import datetime
from pathlib import Path

from .settings import BROWSER_PROFILE, COOKIES_FILE

SIGNIN_URL = ("https://accounts.google.com/ServiceLogin?service=youtube&uilel=3&passive=true"
              "&continue=https%3A%2F%2Fwww.youtube.com%2Fsignin%3Faction_handle_signin%3Dtrue%26next%3D%252F")
KEEP_DOMAINS = ("youtube.com", "google.com", "googlevideo.com")
LOGGED_IN_COOKIES = {"LOGIN_INFO", "SAPISID", "__Secure-3PAPISID"}


def _write_netscape(cookies: list[dict], path: Path = COOKIES_FILE) -> int:
    lines = ["# Netscape HTTP Cookie File", "# Saved by ClipMaster — this is your YouTube login, keep it private.", ""]
    n = 0
    for c in cookies:
        dom = c["domain"]
        if not any(dom.endswith(d) or dom.endswith("." + d) for d in KEEP_DOMAINS):
            continue
        exp = c.get("expires", 0)
        exp = int(exp) if exp and exp > 0 else 0
        lines.append("\t".join([
            dom, "TRUE" if dom.startswith(".") else "FALSE", c.get("path", "/"),
            "TRUE" if c.get("secure") else "FALSE", str(exp), c["name"], c["value"]]))
        n += 1
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return n


def status() -> tuple[bool, str]:
    """(signed_in, human-readable status)."""
    if not COOKIES_FILE.exists():
        return False, "Not signed in. Age-restricted videos won't download."
    txt = COOKIES_FILE.read_text(encoding="utf-8", errors="ignore")
    if not any(f"\t{n}\t" in txt for n in LOGGED_IN_COOKIES):
        return False, "A login file exists but it isn't signed in. Please sign in again."
    when = datetime.fromtimestamp(COOKIES_FILE.stat().st_mtime).strftime("%d %b %Y, %H:%M")
    return True, f"Signed in to YouTube ✓ (saved {when})"


def sign_out() -> str:
    COOKIES_FILE.unlink(missing_ok=True)
    shutil.rmtree(BROWSER_PROFILE, ignore_errors=True)
    return "Signed out. Your saved YouTube login was deleted."


def sign_in(timeout: int = 600, log=print) -> tuple[bool, str]:
    """Open a browser window on Google's sign-in page and wait for the user to log in."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return False, "The sign-in window needs Playwright: run  pip install playwright  then try again."

    BROWSER_PROFILE.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        ctx, last_err = None, None
        # a real installed browser looks normal to Google; bundled Chromium is the last resort
        for channel in ("chrome", "msedge", None):
            try:
                ctx = p.chromium.launch_persistent_context(
                    str(BROWSER_PROFILE), channel=channel, headless=False, no_viewport=True,
                    args=["--disable-blink-features=AutomationControlled", "--start-maximized"],
                    ignore_default_args=["--enable-automation"])
                log(f"Opened sign-in window ({channel or 'chromium'})")
                break
            except Exception as e:
                last_err = e
        if ctx is None:
            return False, (f"Couldn't open a browser window ({last_err}). "
                           "Install Google Chrome, or use “Use my browser's login” instead.")

        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(SIGNIN_URL)
        except Exception:
            pass

        cookies, signed_in, t0 = [], False, time.time()
        while time.time() - t0 < timeout:
            try:
                cookies = ctx.cookies()
            except Exception:
                break  # user closed the window
            names = {c["name"] for c in cookies if "youtube.com" in c["domain"]}
            if names & LOGGED_IN_COOKIES:
                if not signed_in:
                    log("Signed in, saving…")
                signed_in = True
                try:
                    if "youtube.com" in page.url:
                        time.sleep(2)            # let YouTube finish setting its cookies
                        cookies = ctx.cookies()
                        break
                except Exception:
                    break
            if not ctx.pages:
                break
            time.sleep(1)
        try:
            ctx.close()
        except Exception:
            pass

    if not signed_in:
        return False, ("Sign-in wasn't completed. If Google said “This browser or app may not be secure”, "
                       "use “Use my browser's login” instead.")
    n = _write_netscape(cookies)
    return True, f"Signed in to YouTube ✓ (saved {n} login cookies)"


def from_browser(browser: str) -> tuple[bool, str]:
    """Copy the YouTube login from an everyday browser (chrome, edge, firefox, brave…)."""
    try:
        from yt_dlp.cookies import extract_cookies_from_browser
        jar = extract_cookies_from_browser(browser.lower())
    except Exception as e:
        msg = str(e)
        hint = (" Close that browser completely (including the tray icon) and try again."
                if "copy" in msg.lower() or "lock" in msg.lower() or "permission" in msg.lower() else "")
        if "decrypt" in msg.lower() or "dpapi" in msg.lower() or "app-bound" in msg.lower():
            hint = " This browser encrypts its cookies in a way that can't be read; try Firefox or the sign-in window."
        return False, f"Couldn't read {browser}'s cookies: {msg[:200]}.{hint}"

    cookies = [{"domain": c.domain, "path": c.path, "secure": c.secure, "expires": c.expires or 0,
                "name": c.name, "value": c.value} for c in jar]
    yt = {c["name"] for c in cookies if "youtube.com" in c["domain"]}
    if not yt & LOGGED_IN_COOKIES:
        return False, f"You don't seem to be signed in to YouTube in {browser}. Sign in there first, then try again."
    n = _write_netscape(cookies)
    return True, f"Signed in to YouTube ✓ (copied from {browser}, {n} cookies)"
