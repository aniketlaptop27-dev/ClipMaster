"""Download a YouTube video (max 1080p) with yt-dlp."""
from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

ANSI = re.compile(r"\x1b\[[0-9;]*m")

AGE_HINT = """
You're signed in, but YouTube still refused this video. Check these in order:

  1. Open this video in your normal browser, signed in to the SAME Google account.
     If YouTube asks you to verify your age there, do that first, then try again here.
  2. Sign in again (YouTube account tab → Sign out → Sign in to YouTube). Logins can expire.
  3. Close and reopen ClipMaster so it picks up the latest downloader components.
"""

AUTH_HINT = """
This video needs a signed-in YouTube account (age-restricted, members-only or private).
If you were already signed in, the login has probably expired: sign in again.

In the ClipMaster app: click "Sign in to YouTube" (or "Use my browser's login").
From the command line: add  --cookies-from-browser firefox
"""


def download(url: str, out_dir: Path, max_height: int = 1080,
             cookies: str | None = None, cookies_from_browser: str | None = None) -> tuple[Path, dict]:
    """Download `url` into out_dir. Returns (video_path, info_dict).

    If `url` is a path to an existing local file, it is used directly.
    """
    if os.path.exists(url):
        p = Path(url).resolve()
        return p, {"title": p.stem, "id": p.stem, "duration": None}

    import yt_dlp  # imported lazily so local-file mode works without it

    out_dir.mkdir(parents=True, exist_ok=True)
    opts = {
        "format": f"bv*[height<={max_height}][ext=mp4]+ba[ext=m4a]/b[height<={max_height}]/best",
        "merge_output_format": "mp4",
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "no_color": True,
    }
    deno = find_js_runtime()
    if deno:
        opts["js_runtimes"] = {"deno": {"path": deno}}
    if cookies:
        opts["cookiefile"] = cookies
    if cookies_from_browser:
        # "firefox", "chrome", "edge", or "chrome:Profile 1"
        name, _, profile = cookies_from_browser.partition(":")
        opts["cookiesfrombrowser"] = (name, profile or None, None, None)

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            path = Path(ydl.prepare_filename(info)).with_suffix(".mp4")
    except yt_dlp.utils.DownloadError as e:
        msg = ANSI.sub("", str(e)).replace("ERROR: ", "")
        short = msg.split(". ")[0].rstrip(".")
        if not deno and "youtube" in msg.lower():
            raise RuntimeError(f"\nDownload failed: {short}.\n\nYouTube downloads need the Deno component, which "
                               "isn't installed. Close ClipMaster and run ClipMaster.bat again; it installs "
                               "Deno automatically.") from None
        if "age-restricted" in msg or "confirm your age" in msg:
            raise RuntimeError(f"\nDownload failed: {short}.\n{AGE_HINT if cookies or cookies_from_browser else AUTH_HINT}") from None
        if any(s in msg for s in ("Sign in", "--cookies", "members-only", "Private video", "not a bot")):
            raise RuntimeError(f"\nDownload failed: {short}.\n{AUTH_HINT}") from None
        if "Could not copy" in msg or "cookie database" in msg.lower():
            raise RuntimeError("\nCouldn't read the browser's cookies — close that browser completely "
                             "and try again, or use --cookies cookies.txt.") from None
        raise RuntimeError(f"\nDownload failed: {msg}\n\nTip: update the downloader with  pip install -U yt-dlp") from None

    if not path.exists():  # yt-dlp occasionally keeps another container
        matches = sorted(out_dir.glob(f"{info['id']}.*"))
        path = matches[0]
    return path, info


def find_js_runtime() -> str | None:
    """Path to Deno, which yt-dlp needs to decode YouTube's player (and to use your login).

    Installed by pip as the `deno` package (see requirements.txt); a system-wide Deno also works.
    """
    try:
        import deno  # pip package that ships the deno binary
        p = deno.find_deno_bin()
        if p and Path(p).exists():
            return str(p)
    except Exception:
        pass
    return shutil.which("deno")
