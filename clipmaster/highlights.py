"""Find the best highlight moments in a transcript.

Two strategies:
  * "gemini" / "claude" – sends the timestamped transcript to an LLM, which picks
                  self-contained, hook-first moments and gives each a title.
  * "heuristic" – fully offline: scores candidate windows by audio energy, speech pace,
                  hook words, questions/exclamations, and laughter/applause markers.
"auto" uses Gemini if a key is set, else Claude, else the heuristic.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np

HOOK_WORDS = {
    "secret", "never", "always", "mistake", "truth", "crazy", "insane", "best", "worst",
    "biggest", "important", "actually", "nobody", "everyone", "money", "million", "billion",
    "shocking", "realized", "problem", "why", "how", "stop", "wrong", "hack", "lesson",
    "story", "remember", "imagine", "honestly", "literally", "huge", "amazing", "warning",
    "dangerous", "surprising", "free", "rich", "fail", "failed", "success", "hate", "love",
}
REACTION = re.compile(r"\[(laughter|laughs|applause|music)\]|\b(haha+|lol)\b", re.I)


# ---------------------------------------------------------------- helpers
def _sentences(segments: list[dict]) -> list[dict]:
    """Flatten whisper segments into sentence-ish units with timings."""
    units = []
    for s in segments:
        units.append({"start": s["start"], "end": s["end"], "text": s["text"]})
    return units


def _windows(units: list[dict], min_len: float, max_len: float) -> list[tuple[int, int]]:
    """All (i, j) unit ranges whose duration is within [min_len, max_len]."""
    out = []
    for i in range(len(units)):
        for j in range(i, len(units)):
            d = units[j]["end"] - units[i]["start"]
            if d > max_len:
                break
            if d >= min_len:
                out.append((i, j))
    return out


def audio_energy(video: Path, sr: int = 8000) -> tuple[np.ndarray, int]:
    """Per-second RMS loudness of the audio track (normalised 0..1)."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(video), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    n = len(a) // sr
    if n == 0:
        return np.zeros(1), 1
    rms = np.sqrt((a[: n * sr].reshape(n, sr) ** 2).mean(axis=1) + 1e-9)
    rms = (rms - rms.min()) / (rms.max() - rms.min() + 1e-9)
    return rms, 1


def _pick_non_overlapping(cands: list[dict], k: int, gap: float = 5.0) -> list[dict]:
    chosen = []
    for c in sorted(cands, key=lambda c: c["score"], reverse=True):
        if all(c["end"] + gap <= o["start"] or c["start"] >= o["end"] + gap for o in chosen):
            chosen.append(c)
        if len(chosen) == k:
            break
    return sorted(chosen, key=lambda c: c["start"])


def _title_from(text: str, n: int = 7) -> str:
    words = re.sub(r"\s+", " ", text).strip().split(" ")
    t = " ".join(words[:n])
    return (t + "…") if len(words) > n else t


# ---------------------------------------------------------------- heuristic
def heuristic_highlights(segments, video: Path, k: int, min_len: float, max_len: float) -> list[dict]:
    units = _sentences(segments)
    if not units:
        return []
    energy, _ = audio_energy(video)
    global_wps = sum(len(u["text"].split()) for u in units) / max(1.0, units[-1]["end"] - units[0]["start"])

    def unit_score(u):
        words = re.findall(r"[a-zA-Z']+", u["text"].lower())
        hooks = sum(w in HOOK_WORDS for w in words)
        punct = u["text"].count("?") * 0.6 + u["text"].count("!") * 0.8
        react = len(REACTION.findall(u["text"])) * 2.0
        nums = len(re.findall(r"\d", u["text"])) * 0.15
        return hooks * 0.5 + punct + react + nums

    scores = [unit_score(u) for u in units]
    cands = []
    for i, j in _windows(units, min_len, max_len):
        s, e = units[i]["start"], units[j]["end"]
        dur = e - s
        text = " ".join(u["text"] for u in units[i : j + 1])
        en = energy[int(s) : max(int(s) + 1, int(e))]
        loud = float(en.mean()) if len(en) else 0.0
        peaks = float((en > 0.75).mean()) if len(en) else 0.0
        pace = (len(text.split()) / dur) / (global_wps + 1e-9)
        content = sum(scores[i : j + 1]) / (dur / 30.0)
        hook_first = scores[i] * 1.5  # reward windows that open strong
        clean_end = 0.5 if units[j]["text"].rstrip().endswith((".", "!", "?")) else 0.0
        score = loud * 3 + peaks * 2 + min(pace, 1.6) * 1.5 + content + hook_first + clean_end
        cands.append({"start": s, "end": e, "score": round(score, 3), "title": _title_from(units[i]["text"]),
                      "reason": f"energy {loud:.2f}, pace {pace:.2f}x, hooks {content:.1f}"})
    return _pick_non_overlapping(cands, k)


# ---------------------------------------------------------------- LLM (Claude)
LLM_PROMPT = """You are a top short-form video editor. Below is a timestamped transcript of a long video.
Pick the {k} best moments to cut into standalone vertical shorts (TikTok / Reels / YouTube Shorts).

Rules:
- Each clip must be between {min_len:.0f} and {max_len:.0f} seconds long.
- It must make sense on its own with no prior context, open with a strong hook in the first 3 seconds,
  and end on a complete thought (not mid-sentence).
- Prefer: surprising claims, strong opinions, emotional or funny moments, concrete advice, stories with a payoff.
- Clips must not overlap.
- Use start/end times that line up with the transcript line boundaries.

Reply with ONLY a JSON array, no prose:
[{{"start": <seconds>, "end": <seconds>, "title": "<punchy title, max 8 words>", "score": <1-100>, "reason": "<why it works>"}}]

TRANSCRIPT:
{transcript}"""


def _build_prompt(segments, k, min_len, max_len) -> str:
    lines = [f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in segments]
    transcript = "\n".join(lines)[:600_000]  # stay well inside context limits for very long videos
    return LLM_PROMPT.format(k=k, min_len=min_len, max_len=max_len, transcript=transcript)


def _parse_and_snap(text: str, segments, k, min_len, max_len) -> list[dict]:
    m = re.search(r"\[.*\]", text, re.S)
    clips = json.loads(m.group(0) if m else text)
    starts = [s["start"] for s in segments]
    ends = [s["end"] for s in segments]
    out = []
    for c in clips:
        s = min(starts, key=lambda x: abs(x - float(c["start"])))
        e = min(ends, key=lambda x: abs(x - float(c["end"])))
        if e <= s or e - s < min_len * 0.8:
            continue
        if e - s > max_len * 1.15:
            e = s + max_len
        out.append({"start": s, "end": e, "title": str(c.get("title", "")), "score": c.get("score", 0),
                    "reason": str(c.get("reason", ""))})
    return _pick_non_overlapping(out, k)


def claude_highlights(segments, k, min_len, max_len, api_key: str, model: str) -> list[dict]:
    import anthropic

    client = anthropic.Anthropic(api_key=api_key)
    msg = client.messages.create(model=model, max_tokens=4000, messages=[
        {"role": "user", "content": _build_prompt(segments, k, min_len, max_len)}])
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
    return _parse_and_snap(text, segments, k, min_len, max_len)


GEMINI_API = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_FALLBACKS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-pro-latest"]


def _http_json(url: str, api_key: str, body: dict | None = None, timeout: int = 300) -> dict:
    import urllib.error
    import urllib.request

    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                                 method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="ignore")
        try:
            detail = json.loads(detail)["error"]["message"]
        except Exception:
            pass
        raise RuntimeError(f"Gemini HTTP {e.code}: {detail}") from None


def _gemini_available_models(api_key: str) -> list[str]:
    """Ask the API which text models this key can use; newest 'flash' first."""
    names = []
    try:
        data = _http_json(f"{GEMINI_API}/models?pageSize=200", api_key)
        for m in data.get("models", []):
            if "generateContent" in m.get("supportedGenerationMethods", []):
                n = m["name"].split("/", 1)[-1]
                if "gemini" in n and not any(x in n for x in ("embedding", "image", "tts", "audio", "live", "vision")):
                    names.append(n)
    except Exception:
        return []
    flash = sorted([n for n in names if "flash" in n and "lite" not in n], reverse=True)
    return flash + [n for n in names if n not in flash]


def gemini_highlights(segments, k, min_len, max_len, api_key: str, model: str) -> list[dict]:
    body = {
        "contents": [{"role": "user", "parts": [{"text": _build_prompt(segments, k, min_len, max_len)}]}],
        "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"},
    }
    tried, last_err = [], None
    candidates = [model] + [m for m in GEMINI_FALLBACKS if m != model]
    for attempt in range(2):
        for m in candidates:
            if m in tried:
                continue
            tried.append(m)
            try:
                data = _http_json(f"{GEMINI_API}/models/{m}:generateContent", api_key, body)
                parts = data["candidates"][0]["content"]["parts"]
                text = "".join(p.get("text", "") for p in parts)
                clips = _parse_and_snap(text, segments, k, min_len, max_len)
                print(f"  (Gemini model: {m})")
                return clips
            except RuntimeError as e:
                last_err = e
                msg = str(e)
                if "HTTP 400" in msg and "API key" in msg or "HTTP 403" in msg:
                    raise  # bad key — no point trying other models
                continue
            except (KeyError, IndexError, ValueError) as e:
                last_err = e
                continue
        # second pass: models the API actually reports for this key
        candidates = _gemini_available_models(api_key)[:5]
    raise RuntimeError(f"no Gemini model worked ({last_err})")


# ---------------------------------------------------------------- entry
def find_highlights(segments, video: Path, k=5, min_len=20.0, max_len=60.0, provider="auto",
                    gemini_key="", gemini_model="gemini-flash-latest",
                    claude_key="", claude_model="claude-sonnet-5-5", log=print) -> list[dict]:
    if provider == "auto":
        provider = "gemini" if gemini_key else "claude" if claude_key else "heuristic"
    if provider in ("gemini", "claude"):
        name = "Gemini" if provider == "gemini" else "Claude"
        key = gemini_key if provider == "gemini" else claude_key
        if not key:
            log(f"  No {name} API key set — using the offline picker")
        else:
            try:
                if provider == "gemini":
                    clips = gemini_highlights(segments, k, min_len, max_len, key, gemini_model)
                else:
                    clips = claude_highlights(segments, k, min_len, max_len, key, claude_model)
                if clips:
                    log(f"  {name} picked {len(clips)} highlights")
                    return clips
                log(f"  {name} returned nothing usable — using the offline picker")
            except Exception as e:
                log(f"  {name} failed ({e}) — using the offline picker")
    clips = heuristic_highlights(segments, video, k, min_len, max_len)
    log(f"  Offline picker chose {len(clips)} highlights")
    return clips
