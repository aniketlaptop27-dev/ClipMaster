# 🚀 ClipMaster

Paste a long YouTube video, get vertical 9:16 highlight clips with captions, ready for Shorts, Reels and TikTok. It runs on your own PC.

## 📌 Overview

Cutting a two-hour video into short clips by hand takes forever. You scrub through the whole thing, find the good parts, crop each one to vertical, add captions, export, repeat.

ClipMaster does that in one go. Give it a YouTube link (or a video file) and tell it how many clips you want and how long they should be. It downloads the video, transcribes it, picks the moments that work on their own, reframes them to 9:16 so the action stays in shot, and burns in word-by-word captions.

I built it for clipping campaigns, where creators pay per view for short clips of their videos and streams. Speed matters there, and so does following the brief (watermark, #ad), so both are built in.

Everything runs locally. Your videos and your YouTube login stay on your computer. The only thing sent anywhere is the transcript text, to Gemini or Claude, and only if you add a key.

## ✨ Features

* **Picks the highlights for you.** Gemini reads the transcript and chooses self-contained moments with a strong opening line, and gives each clip a title. No key? A built-in offline picker uses loudness, pace and hook words instead.
* **9:16 that follows the action.** The crop tracks motion and faces and favours the middle of the frame, so a flickering HUD or a corner facecam doesn't drag it sideways. It cuts cleanly on scene changes instead of panning across them.
* **Captions in the Shorts style.** Big, bold, three words at a time, with the spoken word highlighted. Hindi, Marathi and other languages work too.
* **Campaign-ready.** Add a brand watermark (with adjustable transparency) and an `#ad` label to every clip.
* **Age-restricted videos.** Sign in to YouTube once from the app and those videos download like any other.
* **Your keys stay yours.** API keys and your YouTube login are stored on your PC only and are excluded from git.

## 🖥️ Screenshots

![ClipMaster](screenshots/app-desktop.png)

## 🛠️ Tech Stack

* **Interface:** [Gradio](https://www.gradio.app/) (a Python web UI that opens in your browser)
* **Backend:** Python 3.10+
* **Speech to text:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
* **Highlight picking:** Google Gemini API (optional, free tier) or Anthropic Claude
* **Video:** FFmpeg, OpenCV, [yt-dlp](https://github.com/yt-dlp/yt-dlp) with Deno
* **Other tools:** Git, GitHub, Playwright (for the YouTube sign-in window)

## 📋 Prerequisites

Before starting, make sure you have:

* [Git](https://git-scm.com/downloads)
* [Python 3.10 or newer](https://www.python.org/downloads/). On Windows, tick **"Add python.exe to PATH"** in the installer.
* FFmpeg. On Windows run `winget install ffmpeg`, on macOS `brew install ffmpeg`, on Ubuntu `sudo apt install ffmpeg`.
* A code editor if you want to change things (VS Code or Cursor)
* Optional: a free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)

## ⚙️ Installation & Setup

**1. Clone the repository**

```
git clone https://github.com/aniketlaptop27-dev/ClipMaster.git
```

**2. Navigate to the project**

```
cd ClipMaster
```

**3. Install dependencies**

On Windows you can skip this step: double-click `ClipMaster.bat` and it creates a virtual environment and installs everything the first time (a few minutes, once).

To do it by hand:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

On macOS or Linux, use `source .venv/bin/activate` for the second line.

**4. Configure environment variables (optional)**

You only need this if you want AI highlight picking, and you can also paste the key in the app's **Settings** tab instead. If you prefer a file:

```
copy .env.example .env
```

(`cp .env.example .env` on macOS or Linux.) Then open `.env` and fill in what you need:

```
GEMINI_API_KEY=your_gemini_key
ANTHROPIC_API_KEY=
CLIPMASTER_PORT=7860
```

`.env` is in `.gitignore`, so it never gets committed. Same for `cookies.txt` (your YouTube login) and the `.clipmaster/` folder (settings you save in the app). Never upload actual secrets.

**5. Start the application**

```
python app.py
```

Or double-click `ClipMaster.bat` on Windows (`ClipMaster.command` on macOS). The app opens in your browser at `http://127.0.0.1:7860`. Keep the terminal window open while you use it; close it to quit.

## 📖 How to Use

1. Start the application.
2. It opens in your browser at `http://127.0.0.1:7860`.
3. No account needed. To download age-restricted videos, open **YouTube account** and click **Sign in to YouTube** once. You log in on Google's own page and ClipMaster never sees your password.
4. In **Create clips**, paste a YouTube link, set the number of clips and the shortest and longest length, then click **Generate clips**. Progress shows live and clips appear as they finish.
5. Download them from the page, or click **Open clips folder** to find them in `output/<video title>/`.

A few extras:

* **Watermark and #ad:** upload a logo under the sliders, set the transparency, and tick the boxes. They're remembered next time. 95% transparency is very faint, so if a campaign wants the logo clearly visible, try 20 to 40%.
* **More options:** switch framing to *Full frame* for screen recordings, raise *Centre focus* if the camera wanders to the sides, and pick the spoken language if auto-detect gets it wrong.

Please only clip videos you have the right to use, such as your own, or creators who run a clipping campaign you've joined.

## 📂 Project Structure

```
ClipMaster/
├── app.py                  the app (Gradio UI): create clips, YouTube account, settings
├── clipmaster/
│   ├── cli.py              the pipeline from link to clips, plus the command line
│   ├── download.py         yt-dlp wrapper, uses your YouTube login when you have one
│   ├── transcribe.py       faster-whisper with word timings, cached per video
│   ├── highlights.py       Gemini / Claude picker and the offline picker
│   ├── reframe.py          action tracking and the 9:16 render, watermark
│   ├── captions.py         word-by-word captions and the #ad label
│   ├── youtube_login.py    "Sign in to YouTube" window
│   └── settings.py         settings and .env loading
├── screenshots/
├── ClipMaster.bat          Windows launcher (sets everything up on first run)
├── ClipMaster.command      macOS / Linux launcher
├── requirements.txt
├── .env.example
├── .gitignore
├── LICENSE
└── README.md
```

## 🔌 API Documentation

There's no web API to call. If you want to script ClipMaster or run it without the UI, use the command line:

```
python -m clipmaster "https://www.youtube.com/watch?v=VIDEO_ID" -n 5 --min-len 20 --max-len 60
```

| Option | Default | What it does |
| --- | --- | --- |
| `-n, --clips` | 5 | How many clips to make |
| `--min-len`, `--max-len` | 20, 60 | Clip length range in seconds |
| `--picker` | auto | `gemini`, `claude`, `heuristic` (offline), or `auto` (Gemini if a key is set) |
| `--reframe` | auto | `track` follows the action, `fit` puts the whole frame on a blurred background |
| `--centre` | 0.7 | How strongly to stay on the middle of the frame (0 to 1) |
| `--whisper` | base | Transcription model: `tiny`, `base`, `small`, `medium`, `large-v3` |
| `--lang` | auto | Spoken language code, e.g. `en`, `hi`, `mr` |
| `--no-captions` | | Skip captions |
| `--watermark FILE` | | Logo image placed bottom-right |
| `--wm-transparency` | 95 | Watermark transparency in percent |
| `--ad` | | Show `#ad` in the top-left corner |
| `--cookies FILE` | | A cookies.txt with your YouTube login |
| `-o, --out` | output | Output folder |

A local file works in place of a link: `python -m clipmaster my_video.mp4`.

## 🐛 Troubleshooting

| Problem | Cause | Fix |
| --- | --- | --- |
| `ffmpeg` is not recognized | FFmpeg isn't installed or isn't on PATH | `winget install ffmpeg`, then close and reopen the terminal (or restart your editor) |
| `python` is not recognized | Python wasn't added to PATH | Reinstall Python and tick **Add python.exe to PATH** |
| "running scripts is disabled" when activating the venv | PowerShell blocks scripts by default | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once |
| `No module named ...` | The virtual environment isn't active | Run `.venv\Scripts\activate` again, or use `ClipMaster.bat` |
| "Sign in to confirm your age" | Age-restricted video | **YouTube account** tab, then **Sign in to YouTube**. Already signed in? Sign out and in again; logins expire after a few weeks |
| Download fails or says Deno is missing | YouTube changed something, or the downloader's helper isn't installed | `pip install -U "yt-dlp[default]" deno`, or just rerun `ClipMaster.bat` |
| "Gemini failed (...), using the offline picker" in the log | Missing, wrong or rate-limited key | Check it with **Test Gemini key** in Settings. Clips still get made either way |
| Transcription is slow | Long video on a CPU | Normal on first run, roughly 10 to 15 minutes per hour of video. Re-runs of the same video skip it |
| Port 7860 already in use | Another app uses that port | Set `CLIPMASTER_PORT=7861` in `.env` |

## 🗺️ Roadmap

* Add a watermark and `#ad` to clips made elsewhere (any MP4), not just ClipMaster's own
* Hashtag suggestions next to each clip title
* Batch mode: drop in a folder of videos and let it run overnight
* Faster rendering with the graphics card (NVENC) when there is one
* A quick trim and approve step before clips are saved

## 🤝 Contributing

Contributions, issues and feature requests are welcome. If you found a bug, open an issue with what you did, what you expected, and the error text from the terminal. For code changes, fork the repo, make your change on a branch, and open a pull request.

## 📄 License

[MIT](LICENSE). The tools ClipMaster uses (FFmpeg, yt-dlp, faster-whisper, Gradio and others) come with their own licenses.

## 👨‍💻 Author

**Aniket Durve**

* GitHub: [@aniketlaptop27-dev](https://github.com/aniketlaptop27-dev)

⭐ If you find this project useful, consider giving it a star!
