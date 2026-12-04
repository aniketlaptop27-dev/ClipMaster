"""Reframe a horizontal clip to 9:16 and render it.

* "track" mode: centre-biased ACTION tracking. Follows where the motion, detail and
  faces are, prefers the middle of the frame, snaps on scene cuts and eases (with a
  dead-zone) within a shot, then crops a 9:16 window along that path.
* "fit"   mode: the full frame centred over a blurred, zoomed copy of itself.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import cv2
import numpy as np

OUT_W, OUT_H = 1080, 1920


def probe(video: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,r_frame_rate:format=duration", "-of", "json", str(video)],
        capture_output=True, check=True, text=True).stdout
    j = json.loads(out)
    st = j["streams"][0]
    num, den = st["r_frame_rate"].split("/")
    return {"w": int(st["width"]), "h": int(st["height"]),
            "fps": float(num) / float(den or 1), "duration": float(j["format"]["duration"])}


def _frames(video: Path, start: float, dur: float, w: int, h: int, vf: str | None = None):
    """Yield BGR frames (h, w, 3) decoded by ffmpeg for [start, start+dur]."""
    cmd = ["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-i", str(video), "-t", f"{dur:.3f}"]
    if vf:
        cmd += ["-vf", vf]
    cmd += ["-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    size = w * h * 3
    try:
        while True:
            buf = p.stdout.read(size)
            if len(buf) < size:
                break
            yield np.frombuffer(buf, np.uint8).reshape(h, w, 3)
    finally:
        p.stdout.close()
        p.wait()


# ------------------------------------------------------------- analysis
YUNET_URL = ("https://github.com/opencv/opencv_zoo/raw/main/models/"
             "face_detection_yunet/face_detection_yunet_2023mar.onnx")
_DET = None


class _Detector:
    """YuNet DNN face detector (accurate, handles angled faces); falls back to Haar."""

    def __init__(self):
        self.yunet = None
        self.haar = None
        model = Path.home() / ".cache" / "clipmaster" / "yunet.onnx"
        try:
            if not model.exists():
                import urllib.request
                model.parent.mkdir(parents=True, exist_ok=True)
                urllib.request.urlretrieve(YUNET_URL, model)
            self.yunet = cv2.FaceDetectorYN.create(str(model), "", (320, 320), 0.7, 0.3, 5000)
        except Exception as e:
            print(f"    (YuNet unavailable: {e}; using Haar cascade)")
            if model.exists() and model.stat().st_size < 10000:
                model.unlink()
        if self.yunet is None:
            path = getattr(cv2, "data", None) and cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            if path and Path(path).exists():
                self.haar = cv2.CascadeClassifier(path)

    def __call__(self, bgr) -> list[tuple[int, int, int, int]]:
        h, w = bgr.shape[:2]
        if self.yunet is not None:
            self.yunet.setInputSize((w, h))
            _, faces = self.yunet.detect(bgr)
            return [tuple(int(v) for v in f[:4]) for f in (faces if faces is not None else [])]
        if self.haar is not None:
            g = cv2.equalizeHist(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY))
            return list(self.haar.detectMultiScale(g, 1.1, 6, minSize=(int(h * 0.08),) * 2))
        return []


def _detector():
    global _DET
    if _DET is None:
        _DET = _Detector()
    return _DET


def action_track(video: Path, start: float, dur: float, info: dict, crop_frac: float,
                 center_bias: float = 0.7, sample_fps: float = 4.0):
    """Find where the action is, sample by sample.

    Each sampled frame gets a left-to-right "interest" profile built from:
      * motion  – pixels that changed since the previous sample (cars, people, explosions)
      * detail  – edges/texture, so a static but busy subject still counts
      * faces   – a boost wherever a face is detected
    The profile is multiplied by a centre weight (`center_bias` 0 = none, 1 = strong) so
    quiet edges and side activity can't pull the camera away from the middle. The best
    9:16 window over that profile gives the target crop centre.

    Returns (times, centres 0..1, cut_flags, face_ratio).
    """
    aw = 960
    ah = int(round(info["h"] * aw / info["w"] / 2) * 2)
    sw, sh = 320, max(2, int(round(ah * 320 / aw)))       # small copy for saliency maths
    det = _detector()

    cols = np.linspace(0, 1, sw)
    sigma = 0.18 + 0.25 * (1 - center_bias)
    centre_w = (1 - center_bias) + center_bias * np.exp(-0.5 * ((cols - 0.5) / sigma) ** 2)
    cw = max(1, int(round(crop_frac * sw)))
    # score each crop position with a bell-shaped window so the action ends up centred in the
    # 9:16 frame, not just somewhere inside it
    kx = np.linspace(-1, 1, cw)
    crop_kernel = 0.25 + np.exp(-0.5 * (kx / 0.4) ** 2)

    times, cuts, motions, details, face_profiles = [], [], [], [], []
    face_hits = 0
    prev_gray = prev_hist = None
    face_limit = 0.5 - 0.25 * center_bias     # faces further from centre than this are ignored
    for i, f in enumerate(_frames(video, start, dur, aw, ah, f"fps={sample_fps},scale={aw}:{ah}")):
        small = cv2.resize(f, (sw, sh), interpolation=cv2.INTER_AREA)
        gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 0)

        hist = cv2.calcHist([small], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3)
        cv2.normalize(hist, hist)
        is_cut = prev_hist is not None and (
            cv2.compareHist(prev_hist, hist, cv2.HISTCMP_CORREL) < 0.5
            or float(cv2.absdiff(gray, prev_gray).mean()) > 40)

        gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
        details.append(np.sqrt(gx * gx + gy * gy).sum(axis=0))

        if prev_gray is not None and not is_cut:
            diff = cv2.absdiff(gray, prev_gray)
            motions.append((diff > 14).sum(axis=0).astype(np.float32))   # changed pixels per column
        else:
            motions.append(None)

        fp = np.zeros(sw, np.float32)
        faces = det(f)
        if len(faces):
            face_hits += 1
            for fx, fy, fw, fh in faces:
                cx = (fx + fw / 2) / aw
                if abs(cx - 0.5) > face_limit:
                    continue                      # e.g. a facecam in the corner
                width = max(fw / aw, 0.04)
                fp += 0.8 * np.exp(-0.5 * ((cols - cx) / width) ** 2)
        face_profiles.append(fp)

        times.append(i / sample_fps)
        cuts.append(bool(is_cut))
        prev_gray, prev_hist = gray, hist

    n = len(times)
    if n == 0:
        return np.array([0.0]), np.array([0.5]), np.array([False]), 0.0

    # Per shot: anything that moves/flickers ALL the time in the same columns (TV static,
    # animated HUD, scrolling ticker, a waving flag at the edge) is treated as background.
    # "Action" is motion above that column's usual level.
    xs = np.full(n, 0.5)
    bounds = [0] + [i for i in range(1, n) if cuts[i]] + [n]
    for a0, b0 in zip(bounds[:-1], bounds[1:]):
        shot_m = [m for m in motions[a0:b0] if m is not None]
        base_m = np.median(np.stack(shot_m), axis=0) if len(shot_m) >= 3 else np.zeros(sw, np.float32)
        base_d = np.median(np.stack(details[a0:b0]), axis=0) if b0 - a0 >= 3 else np.zeros(sw, np.float32)
        for i in range(a0, b0):
            d = np.maximum(details[i] - 0.5 * base_d, 0)
            d /= d.max() + 1e-6
            if motions[i] is not None:
                m = np.maximum(motions[i] - base_m * 1.2, 0)
                m_strength = m.max()
                m /= m_strength + 1e-6
                spread = float((m > 0.3).mean())
                mw = 0.8 if (m_strength > sh * 0.02 and spread < 0.6) else 0.2   # wide motion = camera pan
                prof = mw * m + (1 - mw) * d
            else:
                prof = d
            prof = (prof + face_profiles[i])
            prof = np.convolve(prof, np.ones(9) / 9, mode="same") * centre_w
            win = np.convolve(prof, crop_kernel, mode="valid")
            xs[i] = (int(np.argmax(win)) + cw / 2) / sw if win.max() > 1e-3 else 0.5

    return np.array(times), xs, np.array(cuts, dtype=bool), face_hits / n


def camera_path(times, xs, cuts, n_frames: int, fps: float, crop_frac: float,
                deadzone: float = 0.05, ease: float = 0.15) -> np.ndarray:
    """Turn noisy per-sample targets into a smooth per-frame crop centre (0..1).

    Within a shot the camera eases toward the target and ignores small moves (dead-zone);
    on a scene cut it jumps straight to the new subject instead of panning across.
    """
    half = crop_frac / 2
    if len(xs) == 0:
        return np.full(n_frames, 0.5)

    # median filter inside each shot (never across a cut)
    xs = xs.copy()
    bounds = [0] + [i for i in range(1, len(xs)) if cuts[i]] + [len(xs)]
    for a, b in zip(bounds[:-1], bounds[1:]):
        seg = xs[a:b]
        k = min(5, len(seg) | 1)
        if k >= 3:
            pad = np.pad(seg, k // 2, mode="edge")
            xs[a:b] = [np.median(pad[j:j + k]) for j in range(len(seg))]

    ft = np.arange(n_frames) / fps
    idx = np.clip(np.searchsorted(times, ft, side="right") - 1, 0, len(xs) - 1)
    target = np.clip(np.interp(ft, times, xs), half, 1 - half)
    cut_frames = set()
    for i in np.nonzero(cuts)[0]:
        cut_frames.add(int(np.searchsorted(ft, times[i])))

    cam = np.empty(n_frames)
    pos = goal = target[0]
    per_frame_ease = 1 - (1 - ease) ** (30.0 / fps)   # same feel at any frame rate
    for i in range(n_frames):
        t = target[i]
        if i in cut_frames:
            # hold the new shot's target, not an interpolation between shots
            t = float(np.clip(xs[idx[i]], half, 1 - half))
            pos = goal = t
        elif abs(t - goal) > deadzone:
            goal = t
        pos += (goal - pos) * per_frame_ease
        cam[i] = pos
    return np.clip(cam, half, 1 - half)


# ------------------------------------------------------------- render
def _encoder(audio_src: Path, start: float, dur: float, out: Path, ass: Path | None,
             fps: float, raw_input: bool, fit_graph: str | None = None,
             watermark: Path | None = None, wm_transparency: float = 0.95, workdir: Path | None = None):
    """Build the ffmpeg command: [fit/blur] → captions & #ad → watermark → H.264 MP4.

    Files referenced inside the filter graph (captions, watermark) are passed by bare
    name and ffmpeg runs inside their folder, which avoids Windows path-escaping trouble.
    """
    cmd = ["ffmpeg", "-y", "-v", "error"]
    if raw_input:
        cmd += ["-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OUT_W}x{OUT_H}", "-r", f"{fps:.5f}", "-i", "-"]
    cmd += ["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(audio_src)]

    g = [f"[0:v]{fit_graph}[v1]" if fit_graph else "[0:v]null[v1]"]
    last = "v1"
    if ass is not None:
        g.append(f"[{last}]ass={ass.name}[v2]")
        last = "v2"
    if watermark is not None:
        alpha = max(0.0, min(1.0, 1.0 - wm_transparency))
        wm_w = int(OUT_W * 0.24)
        g.append(f"movie={watermark.name},scale={wm_w}:-1,format=rgba,"
                 f"colorchannelmixer=aa={alpha:.3f}[wm]")
        g.append(f"[{last}][wm]overlay=W-w-40:H-h-60:format=auto[v3]")
        last = "v3"
    cmd += ["-filter_complex", ";".join(g), "-map", f"[{last}]", "-map", "1:a?" if raw_input else "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out)]
    return cmd, str(workdir) if workdir else None


def render_clip(video: Path, start: float, end: float, out: Path, ass: Path | None = None,
                mode: str = "auto", center_bias: float = 0.7, log=print,
                watermark: Path | None = None, wm_transparency: float = 0.95) -> str:
    """Render one 9:16 clip. Returns the mode used ("track" or "fit").

    auto/track – centre-biased action tracking (follows motion, detail and faces)
    fit        – whole frame over a blurred background
    """
    info = probe(video)
    dur = end - start
    fps = min(info["fps"], 60.0)
    W, H = info["w"], info["h"]
    out = out.resolve()

    crop_w = int(round(H * 9 / 16 / 2) * 2)
    if crop_w >= W:  # source is already vertical-ish
        mode = "fit"
    if mode == "auto":
        mode = "track"

    if mode == "track":
        times, xs, cuts, face_ratio = action_track(video, start, dur, info, crop_w / W, center_bias)
        log(f"    action tracking: {int(cuts.sum())} scene cuts, faces in {face_ratio:.0%} of samples")

    # everything the filter graph reads must sit in one folder (see _encoder)
    if ass is not None:
        workdir = ass.parent
    else:
        import tempfile
        workdir = Path(tempfile.mkdtemp(prefix="clipmaster_"))
    wm_local = None
    if watermark is not None:
        import shutil
        wm_local = workdir / f"watermark{Path(watermark).suffix.lower()}"
        if Path(watermark).resolve() != wm_local.resolve():
            shutil.copyfile(watermark, wm_local)
    extra = dict(watermark=wm_local, wm_transparency=wm_transparency, workdir=workdir)

    if mode == "fit":
        vf = (f"split[a][b];[a]scale={OUT_W}:{OUT_H}:force_original_aspect_ratio=increase,"
              f"crop={OUT_W}:{OUT_H},boxblur=30:3,eq=brightness=-0.08[bg];"
              f"[b]scale={OUT_W}:-2[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,fps={fps:.5f}")
        cmd, cwd = _encoder(video, start, dur, out, ass, fps, raw_input=False, fit_graph=vf, **extra)
        subprocess.run(cmd, check=True, cwd=cwd)
        return "fit"

    # --- track: decode full-res frames, crop along camera path, pipe to encoder
    n_frames = int(round(dur * fps))
    cam = camera_path(times, xs, cuts, n_frames, fps, crop_w / W)
    cmd, cwd = _encoder(video, start, dur, out, ass, fps, raw_input=True, **extra)
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, cwd=cwd)
    try:
        for i, f in enumerate(_frames(video, start, dur, W, H, f"fps={fps:.5f}")):
            c = cam[min(i, n_frames - 1)]
            x0 = int(round(c * W - crop_w / 2))
            x0 = max(0, min(W - crop_w, x0))
            crop = f[:, x0:x0 + crop_w]
            frame = cv2.resize(crop, (OUT_W, OUT_H), interpolation=cv2.INTER_LANCZOS4 if crop_w < OUT_W else cv2.INTER_AREA)
            enc.stdin.write(frame.tobytes())
    finally:
        enc.stdin.close()
        enc.wait()
    if enc.returncode != 0:
        raise RuntimeError(f"ffmpeg encoder failed for {out.name}")
    return "track"
