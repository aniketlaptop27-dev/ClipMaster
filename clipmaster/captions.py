"""Animated, word-by-word "shorts style" captions as an ASS subtitle file."""
from __future__ import annotations

from pathlib import Path


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(w: str) -> str:
    return w.replace("\\", "").replace("{", "(").replace("}", ")")


def build_ass(segments: list[dict], start: float, end: float, out: Path,
              width=1080, height=1920, words_per_line=3, font="Arial Black",
              font_size=88, highlight="&H0000E5FF", uppercase=True,
              captions: bool = True, ad_tag: bool = False) -> Path | None:
    """Write captions for [start, end] of the source video, re-timed to start at 0.

    Shows `words_per_line` words at a time; the word being spoken pops in the
    highlight colour (ASS colours are &HAABBGGRR — default is yellow).
    `ad_tag` adds a "#ad" label in the top-left corner for the whole clip.
    """
    words = [w for s in segments for w in s.get("words", [])
             if w["end"] > start and w["start"] < end] if captions else []
    if not words and not ad_tag:
        return None

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Ad,Arial,58,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,4,2,7,50,50,70,1
Style: Cap,{font},{font_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,1,0,1,7,3,2,60,60,{int(height*0.26)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    if ad_tag:
        lines.append(f"Dialogue: 1,{_ts(0)},{_ts(end - start + 1)},Ad,,0,0,0,,#ad")
    for g in range(0, len(words), words_per_line):
        group = words[g : g + words_per_line]
        nxt = words[g + words_per_line]["start"] if g + words_per_line < len(words) else group[-1]["end"] + 0.3
        for i, w in enumerate(group):
            ws = w["start"] - start
            we = (group[i + 1]["start"] if i + 1 < len(group) else min(nxt, group[-1]["end"] + 0.4)) - start
            if we <= ws:
                we = ws + 0.08
            parts = []
            for j, x in enumerate(group):
                txt = _esc(x["word"].upper() if uppercase else x["word"])
                if j == i:
                    # active word: colour + quick pop
                    parts.append(r"{\c" + highlight + r"\fscx112\fscy112\t(0,80,\fscx100\fscy100)}" + txt + r"{\r}")
                else:
                    parts.append(txt)
            lines.append(f"Dialogue: 0,{_ts(ws)},{_ts(we)},Cap,,0,0,0,,{' '.join(parts)}")

    out.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")
    return out
