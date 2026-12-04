"""One-command pipeline: YouTube link → highlight shorts in 9:16.

    python -m clipmaster "https://www.youtube.com/watch?v=..." --clips 5
(or just double-click ClipMaster.bat for the app)
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from . import settings as cfg
from .captions import build_ass
from .download import download
from .highlights import find_highlights
from .reframe import render_clip
from .transcribe import transcribe


def slug(s: str, n: int = 40) -> str:
    s = re.sub(r"[^\w\s-]", "", s).strip().lower()
    return re.sub(r"[\s_-]+", "-", s)[:n].strip("-") or "clip"


def run(url: str, out_dir: str | None = None, clips: int = 5, min_len: float = 20, max_len: float = 60,
        provider: str | None = None, reframe: str = "auto", captions: bool = True,
        whisper_model: str | None = None, language: str | None = None, center_bias: float = 0.7,
        cookies: str | None = None, cookies_from_browser: str | None = None,
        log=print, on_clip=None, watermark: str | None = None, wm_transparency: float = 0.95,
        ad_tag: bool = False) -> list[dict]:
    """Full pipeline. `log(msg)` receives progress lines; `on_clip(result)` fires after each clip."""
    s = cfg.load()
    t0 = time.time()
    out = Path(out_dir or s["output_dir"]).resolve()
    work = out / ".work"
    work.mkdir(parents=True, exist_ok=True)

    if not cookies and not cookies_from_browser:
        for cand in (cfg.COOKIES_FILE, Path.cwd() / "cookies.txt"):
            if cand.exists():
                cookies = str(cand)
                log("   (signed in to YouTube — using your saved login)")
                break

    log("1/4 Downloading video…")
    video, info = download(url, work / "src", cookies=cookies, cookies_from_browser=cookies_from_browser)
    video = video.resolve()
    vid = info.get("id") or video.stem
    title = info.get("title") or video.stem
    log(f"   {title}")

    wm = whisper_model or s["whisper_model"]
    log(f"2/4 Transcribing speech (model '{wm}')…")
    segments = transcribe(video, work / f"{vid}.transcript.json", wm, language, log=log)
    if not segments:
        raise RuntimeError("No speech found in this video, so there is nothing to base highlights on.")

    log("3/4 Finding highlights…")
    picks = find_highlights(segments, video, clips, min_len, max_len, provider or s["provider"],
                            s["gemini_api_key"], s["gemini_model"],
                            s["anthropic_api_key"], s["claude_model"], log=log)
    if not picks:
        raise RuntimeError("Couldn't find any highlight windows. Try a lower minimum clip length.")

    log(f"4/4 Rendering {len(picks)} vertical clips…")
    clip_dir = out / slug(title, 50)
    clip_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for n, c in enumerate(picks, 1):
        name = f"{n:02d}_{slug(c['title'] or 'highlight')}"
        dst = clip_dir / f"{name}.mp4"
        ass = build_ass(segments, c["start"], c["end"], work / f"{name}.ass", captions=captions, ad_tag=ad_tag)
        log(f"   [{n}/{len(picks)}] {c['start']/60:5.1f}m → {c['end']/60:5.1f}m  {c['title']}")
        used = render_clip(video, c["start"], c["end"], dst, ass, reframe, center_bias, log=log,
                           watermark=Path(watermark) if watermark else None, wm_transparency=wm_transparency)
        r = {**c, "file": str(dst), "reframe": used, "duration": round(c["end"] - c["start"], 1)}
        results.append(r)
        if on_clip:
            on_clip(r)

    (clip_dir / "highlights.json").write_text(json.dumps(
        {"source": url, "title": title, "clips": results}, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"Done in {time.time()-t0:.0f}s → {clip_dir}")
    return results


def main():
    ap = argparse.ArgumentParser(prog="clipmaster", description="Long YouTube video → 9:16 highlight shorts, in one go.")
    ap.add_argument("url", help="YouTube URL (or a path to a local video file)")
    ap.add_argument("-n", "--clips", type=int, default=5, help="how many shorts to make (default 5)")
    ap.add_argument("-o", "--out", default=None, help="output folder (default ./output)")
    ap.add_argument("--min-len", type=float, default=20, help="min clip length in seconds (default 20)")
    ap.add_argument("--max-len", type=float, default=60, help="max clip length in seconds (default 60)")
    ap.add_argument("--picker", choices=["auto", "gemini", "claude", "heuristic"], default=None,
                    help="highlight picker (default: from settings; auto = Gemini if key set)")
    ap.add_argument("--reframe", choices=["auto", "track", "fit"], default="auto",
                    help="track = follow the action; fit = full frame on blurred background")
    ap.add_argument("--centre", type=float, default=0.7, help="centre focus 0..1 (default 0.7)")
    ap.add_argument("--no-captions", action="store_true", help="don't burn in captions")
    ap.add_argument("--whisper", default=None, help="whisper model: tiny/base/small/medium/large-v3")
    ap.add_argument("--lang", default=None, help="spoken language code, e.g. en, hi (auto-detect if omitted)")
    ap.add_argument("--cookies-from-browser", metavar="BROWSER",
                    help="use your YouTube login from a browser: firefox, chrome, edge, brave")
    ap.add_argument("--cookies", metavar="FILE", help="path to a Netscape-format cookies.txt")
    ap.add_argument("--watermark", metavar="IMAGE", help="logo image (PNG/JPG/WebP) shown bottom-right")
    ap.add_argument("--wm-transparency", type=float, default=95, help="watermark transparency %% (default 95)")
    ap.add_argument("--ad", action="store_true", help='show "#ad" in the top-left corner')
    a = ap.parse_args()
    try:
        run(a.url, a.out, a.clips, a.min_len, a.max_len, a.picker, a.reframe, not a.no_captions,
            a.whisper, a.lang, a.centre, a.cookies, a.cookies_from_browser,
            watermark=a.watermark, wm_transparency=a.wm_transparency / 100, ad_tag=a.ad)
    except RuntimeError as e:
        raise SystemExit(f"\n{e}")


if __name__ == "__main__":
    main()
