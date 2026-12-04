"""ClipMaster — desktop-style app. Double-click ClipMaster.bat (or run `python app.py`)."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

import gradio as gr

from clipmaster import settings as cfg
from clipmaster import youtube_login as yt
from clipmaster.cli import run

LANGS = {"Auto-detect": None, "English": "en", "Hindi": "hi", "Marathi": "mr", "Tamil": "ta",
         "Telugu": "te", "Bengali": "bn", "Gujarati": "gu", "Spanish": "es", "Portuguese": "pt",
         "French": "fr", "German": "de", "Japanese": "ja", "Korean": "ko", "Arabic": "ar"}
PICKERS = {"Auto (Gemini if key set)": "auto", "Gemini": "gemini", "Claude": "claude", "Offline (no AI)": "heuristic"}
QUALITY = {"Fast": "base", "Better": "small", "Best (slow)": "medium"}


# ------------------------------------------------------------------ create tab
def remember_branding(wm_on, wm_img, wm_tr, ad):
    """Save the logo + toggles so they're pre-filled next time."""
    import shutil
    if wm_img and Path(wm_img).resolve() != cfg.WATERMARK_FILE.resolve():
        cfg.DATA.mkdir(parents=True, exist_ok=True)
        try:
            from PIL import Image
            Image.open(wm_img).convert("RGBA").save(cfg.WATERMARK_FILE)
        except Exception:
            shutil.copyfile(wm_img, cfg.WATERMARK_FILE)
    cfg.save(watermark_on=bool(wm_on), wm_transparency=float(wm_tr), ad_tag=bool(ad))


def generate(url, n_clips, min_len, max_len, framing, centre, captions, lang, quality,
             wm_on, wm_img, wm_tr, ad):
    url = (url or "").strip()
    if not url:
        raise gr.Error("Paste a YouTube link first.")
    if wm_on and not wm_img:
        raise gr.Error("Watermark is switched on but no logo image is uploaded.")
    remember_branding(wm_on, wm_img, wm_tr, ad)
    watermark = str(cfg.WATERMARK_FILE) if (wm_on and cfg.WATERMARK_FILE.exists()) else (wm_img if wm_on else None)
    if min_len > max_len:
        min_len, max_len = max_len, min_len

    q: queue.Queue = queue.Queue()
    lines, clips = [], []
    result = {}

    def worker():
        try:
            result["clips"] = run(
                url, clips=int(n_clips), min_len=float(min_len), max_len=float(max_len),
                reframe="fit" if framing.startswith("Full") else "track", center_bias=float(centre),
                captions=bool(captions), whisper_model=QUALITY.get(quality, "base"), language=LANGS.get(lang),
                log=lambda m: q.put(("log", m)), on_clip=lambda r: q.put(("clip", r)),
                watermark=watermark, wm_transparency=float(wm_tr) / 100, ad_tag=bool(ad))
        except Exception as e:
            result["error"] = str(e)
        finally:
            q.put(("done", None))

    threading.Thread(target=worker, daemon=True).start()
    while True:
        kind, val = q.get()
        if kind == "log":
            lines.append(val.rstrip())
        elif kind == "clip":
            clips.append(val)
        elif kind == "done":
            break
        yield ("\n".join(lines[-200:]),
               [(c["file"], f"{i+1}. {c['title']}  ({c['duration']:.0f}s)") for i, c in enumerate(clips)],
               [c["file"] for c in clips] or None)

    if "error" in result:
        lines.append("")
        lines.append("✗ " + result["error"])
    elif clips:
        lines.append(f"\n✓ {len(clips)} clips ready")
    yield ("\n".join(lines[-200:]),
           [(c["file"], f"{i+1}. {c['title']}  ({c['duration']:.0f}s)") for i, c in enumerate(clips)],
           [c["file"] for c in clips] or None)


def open_output():
    folder = Path(cfg.load()["output_dir"])
    folder.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform.startswith("win"):
            os.startfile(folder)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
    except Exception:
        pass
    gr.Info(f"Clips are saved in {folder}")


# ------------------------------------------------------------------ account tab
def account_status():
    ok, msg = yt.status()
    return ("### 🟢 " if ok else "### ⚪ ") + msg


def do_sign_in():
    gr.Info("A browser window is opening. Sign in to your Google account there, then come back.")
    ok, msg = yt.sign_in()
    (gr.Info if ok else gr.Warning)(msg)
    return account_status()


def do_from_browser(browser):
    ok, msg = yt.from_browser(browser.lower())
    (gr.Info if ok else gr.Warning)(msg)
    return account_status()


def do_sign_out():
    gr.Info(yt.sign_out())
    return account_status()


def load_branding():
    s = cfg.load()
    img = str(cfg.WATERMARK_FILE) if cfg.WATERMARK_FILE.exists() else None
    return bool(s["watermark_on"] and img), img, s["wm_transparency"], bool(s["ad_tag"])


PORT = int(os.environ.get("CLIPMASTER_PORT", "7860"))   # set in .env if 7860 is taken


# ------------------------------------------------------------------ settings tab
def load_settings():
    s = cfg.load()
    picker = next((k for k, v in PICKERS.items() if v == s["provider"]), "Auto (Gemini if key set)")
    return picker, s["gemini_api_key"], s["gemini_model"], s["anthropic_api_key"]


def save_settings(picker, gkey, gmodel, ckey):
    cfg.save(provider=PICKERS.get(picker, "auto"), gemini_api_key=(gkey or "").strip(),
             gemini_model=(gmodel or "gemini-flash-latest").strip(), anthropic_api_key=(ckey or "").strip())
    gr.Info("Settings saved.")


def test_gemini(gkey, gmodel):
    from clipmaster.highlights import gemini_highlights
    gkey = (gkey or "").strip()
    if not gkey:
        raise gr.Error("Paste your Gemini API key first.")
    segs = [{"start": 0.0, "end": 25.0, "text": "This is a short test so the key can be checked."},
            {"start": 25.0, "end": 50.0, "text": "If you can read this, the Gemini key works."}]
    try:
        gemini_highlights(segs, 1, 20, 60, gkey, (gmodel or "gemini-flash-latest").strip())
        gr.Info("Gemini key works ✓")
    except Exception as e:
        raise gr.Error(f"Gemini key test failed: {e}")


# ------------------------------------------------------------------ layout
CSS = """
#title {text-align:center; margin-bottom:0}
#subtitle {text-align:center; opacity:.7; margin-top:0}
#go {min-height:52px; font-size:1.1em}
footer {display:none !important}
"""

with gr.Blocks(title="ClipMaster") as demo:
    gr.Markdown("# 🎬 ClipMaster", elem_id="title")
    gr.Markdown("Paste a long YouTube video, get vertical 9:16 highlight shorts.", elem_id="subtitle")
    acct_banner = gr.Markdown()

    with gr.Tab("Create clips"):
        with gr.Row(equal_height=True):
            url = gr.Textbox(label="YouTube link", placeholder="https://www.youtube.com/watch?v=…", scale=5,
                             min_width=300)
            go = gr.Button("Generate clips", variant="primary", elem_id="go", scale=1, min_width=200)
        with gr.Row():
            n_clips = gr.Slider(1, 20, value=5, step=1, label="Number of clips")
            min_len = gr.Slider(10, 120, value=20, step=5, label="Shortest clip (seconds)")
            max_len = gr.Slider(15, 180, value=60, step=5, label="Longest clip (seconds)")
        with gr.Group():
            with gr.Row(equal_height=True):
                with gr.Column(scale=1, min_width=200):
                    wm_img = gr.Image(label="Watermark logo (PNG, JPG, WebP)", type="filepath",
                                      image_mode="RGBA", format="png", height=170, sources=["upload"])
                with gr.Column(scale=2):
                    wm_on = gr.Checkbox(value=False, label="Add watermark (bottom-right)")
                    wm_tr = gr.Slider(0, 100, value=95, step=1, label="Watermark transparency (%)",
                                      info="95% = very faint. Lower it if the logo must be clearly visible.")
                    ad = gr.Checkbox(value=False, label='Show "#ad" (top-left)')
        with gr.Accordion("More options", open=False):
            with gr.Row():
                framing = gr.Radio(["Follow the action", "Full frame (blurred background)"],
                                   value="Follow the action", label="Framing")
                centre = gr.Slider(0, 1, value=0.7, step=0.05, label="Centre focus",
                                   info="Higher = stay on the middle of the frame and ignore activity at the sides")
            with gr.Row():
                captions = gr.Checkbox(value=True, label="Add captions")
                lang = gr.Dropdown(list(LANGS), value="Auto-detect", label="Spoken language")
                quality = gr.Dropdown(list(QUALITY), value="Fast", label="Transcription quality")
        log = gr.Textbox(label="Progress", lines=10, max_lines=10, autoscroll=True)
        gallery = gr.Gallery(label="Your clips", columns=4, height="auto", object_fit="contain", preview=False)
        with gr.Row():
            files = gr.File(label="Download", file_count="multiple", scale=4)
            open_btn = gr.Button("📂 Open clips folder", scale=1)

    with gr.Tab("YouTube account"):
        gr.Markdown("Sign in once to download **age-restricted** videos. You log in on Google's own page "
                    "and ClipMaster never sees your password; it only keeps the YouTube session, "
                    "on this computer.")
        acct = gr.Markdown()
        with gr.Row():
            sign_in_btn = gr.Button("🔐 Sign in to YouTube", variant="primary")
            sign_out_btn = gr.Button("Sign out")
        gr.Markdown("**Sign-in window blocked by Google?** Copy the login from a browser where you're "
                    "already signed in to YouTube instead (Firefox works best; close Chrome/Edge first):")
        with gr.Row():
            browser = gr.Dropdown(["Firefox", "Chrome", "Edge", "Brave", "Opera"], value="Firefox",
                                  label="Browser", scale=2)
            from_browser_btn = gr.Button("Use my browser's login", scale=1)

    with gr.Tab("Settings"):
        gr.Markdown("**AI highlight picker.** Get a free Gemini key at "
                    "[aistudio.google.com/apikey](https://aistudio.google.com/apikey) and paste it below.")
        picker = gr.Radio(list(PICKERS), label="Who picks the highlights")
        with gr.Row():
            gkey = gr.Textbox(label="Gemini API key", type="password", scale=3)
            gmodel = gr.Textbox(label="Gemini model", scale=2,
                                info="Leave as gemini-flash-latest unless you want a specific model")
        ckey = gr.Textbox(label="Claude API key (optional)", type="password")
        with gr.Row():
            save_btn = gr.Button("💾 Save settings", variant="primary")
            test_btn = gr.Button("Test Gemini key")

    # wiring
    go.click(generate, [url, n_clips, min_len, max_len, framing, centre, captions, lang, quality,
             wm_on, wm_img, wm_tr, ad],
             [log, gallery, files])
    url.submit(generate, [url, n_clips, min_len, max_len, framing, centre, captions, lang, quality,
             wm_on, wm_img, wm_tr, ad],
               [log, gallery, files])
    open_btn.click(open_output)
    sign_in_btn.click(do_sign_in, None, acct).then(account_status, None, acct_banner)
    from_browser_btn.click(do_from_browser, browser, acct).then(account_status, None, acct_banner)
    sign_out_btn.click(do_sign_out, None, acct).then(account_status, None, acct_banner)
    save_btn.click(save_settings, [picker, gkey, gmodel, ckey])
    test_btn.click(test_gemini, [gkey, gmodel])
    demo.load(account_status, None, acct).then(account_status, None, acct_banner)
    demo.load(load_settings, None, [picker, gkey, gmodel, ckey])
    demo.load(load_branding, None, [wm_on, wm_img, wm_tr, ad])
    wm_img.upload(lambda: True, None, wm_on)   # uploading a logo switches the watermark on


def main():
    s = cfg.load()
    demo.queue().launch(css=CSS, theme=gr.themes.Soft(primary_hue="violet"), allowed_paths=[s["output_dir"]],
                        server_port=PORT, inbrowser=os.environ.get("CLIPMASTER_NO_BROWSER") is None)


if __name__ == "__main__":
    main()
