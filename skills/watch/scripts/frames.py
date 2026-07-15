#!/usr/bin/env python3
"""Frame extraction (scene-aware / keyframe / uniform) + perceptual dedup.

Also home to the shared time helpers (parse_time / format_time) used across the
engine, so there is no extra shared module.

ffmpeg never receives `--`; every path is resolved absolute. The fps ceiling is
a parameter threaded through the call chain, never a mutated global.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_FPS_CEILING = 2.0
FAST_FPS_CEILING = 8.0

SCENE_THRESHOLD = 0.20
SCENE_MIN_FRAMES = 8       # below this, treat the clip as static -> uniform
KEYFRAME_MIN = 4           # below this, keyframe pass is too sparse -> uniform
MAX_READ_DIMENSION = 1998  # image-reader height ceiling
DEDUP_THUMB = 16
DEDUP_THRESHOLD = 2.0
SHOWINFO_TS_RE = re.compile(r"pts_time:([0-9.]+)")


# ---------------------------------------------------------------- time helpers
def parse_time(value) -> float | None:
    """Parse SS, MM:SS, or HH:MM:SS (optional .ms) into seconds. None -> None."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s:
        return None
    parts = s.split(":")
    try:
        if len(parts) == 1:
            return float(parts[0])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError:
        pass
    raise SystemExit(f"Cannot parse time {value!r} (expected SS, MM:SS, HH:MM:SS)")


def format_time(seconds: float) -> str:
    total = int(round(seconds or 0))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _abs(p) -> str:
    return str(Path(p).expanduser().resolve())


def _scale(resolution: int) -> str:
    return (
        f"scale=w='min({resolution},iw)':h='min({MAX_READ_DIMENSION},ih)':"
        "force_original_aspect_ratio=decrease:force_divisible_by=2"
    )


def _require_ffmpeg() -> None:
    if shutil.which("ffmpeg") is None:
        raise SystemExit("ffmpeg not found. Run doctor.py.")


def _clamp_fps(fps: float, duration: float, max_frames: int, ceiling: float):
    fps = min(fps, ceiling)
    target = min(max_frames, max(1, int(round(fps * duration))))
    return fps, target


def auto_fps(duration: float, max_frames: int, fps_ceiling: float = DEFAULT_FPS_CEILING):
    if duration <= 0:
        return min(1.0, fps_ceiling), 1
    if duration <= 30:
        target = min(max_frames, max(12, int(round(duration))))
    elif duration <= 60:
        target = min(max_frames, 40)
    elif duration <= 180:
        target = min(max_frames, 60)
    elif duration <= 600:
        target = min(max_frames, 80)
    else:
        target = max_frames
    return _clamp_fps(target / duration, duration, max_frames, fps_ceiling)


def auto_fps_focus(duration: float, max_frames: int, fps_ceiling: float = DEFAULT_FPS_CEILING):
    if duration <= 0:
        return min(fps_ceiling, 2.0), 2
    if duration <= 5:
        target = min(max_frames, max(10, int(round(duration * 6))))
    elif duration <= 15:
        target = min(max_frames, max(30, int(round(duration * 4))))
    elif duration <= 30:
        target = min(max_frames, 60)
    elif duration <= 60:
        target = min(max_frames, 80)
    else:
        target = max_frames
    return _clamp_fps(target / duration, duration, max_frames, fps_ceiling)


# ---------------------------------------------------------------- extraction
def _seek_args(start, end) -> list[str]:
    args: list[str] = []
    if start is not None:
        args += ["-ss", f"{float(start):.3f}"]
    if end is not None:
        args += ["-to", f"{float(end):.3f}"]
    return args


def _uniform(video_path, out_dir, *, fps, resolution, max_frames, start, end):
    _require_ffmpeg()
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("frame_*.jpg"):
        old.unlink()
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    cmd += _seek_args(start, end)
    cmd += ["-i", _abs(video_path), "-vf", f"fps={fps},{_scale(resolution)}",
            "-frames:v", str(max_frames), "-q:v", "4", str(out_dir / "frame_%04d.jpg")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ffmpeg frame extraction failed: {r.stderr.strip()}")
    offset = float(start or 0.0)
    files = sorted(out_dir.glob("frame_*.jpg"))
    return [
        {"index": i, "timestamp": round(offset + (i / fps if fps > 0 else 0.0), 2),
         "path": str(p), "reason": "uniform"}
        for i, p in enumerate(files)
    ]


def _scene_candidates(video_path, out_dir, *, resolution, start, end):
    _require_ffmpeg()
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("frame_*.jpg"):
        old.unlink()
    vf = f"select='eq(n\\,0)+gt(scene\\,{SCENE_THRESHOLD})',{_scale(resolution)},showinfo"
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "info", "-y"]
    cmd += _seek_args(start, end)
    cmd += ["-i", _abs(video_path), "-vf", vf, "-vsync", "vfr",
            "-q:v", "4", str(out_dir / "frame_%04d.jpg")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ffmpeg scene extraction failed: {r.stderr.strip()}")
    offset = float(start or 0.0)
    ts = [round(offset + float(m.group(1)), 2) for m in SHOWINFO_TS_RE.finditer(r.stderr)]
    files = sorted(out_dir.glob("frame_*.jpg"))
    out = []
    for i, p in enumerate(files):
        out.append({"index": i, "timestamp": ts[i] if i < len(ts) else offset,
                    "path": str(p), "reason": "first-frame" if i == 0 else "scene-change"})
    return out


def _keyframe_candidates(video_path, out_dir, *, resolution, start, end):
    _require_ffmpeg()
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("frame_*.jpg"):
        old.unlink()
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "info", "-y"]
    cmd += _seek_args(start, end)
    cmd += ["-skip_frame", "nokey", "-i", _abs(video_path),
            "-vf", f"{_scale(resolution)},showinfo", "-vsync", "vfr",
            "-q:v", "4", str(out_dir / "frame_%04d.jpg")]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"ffmpeg keyframe extraction failed: {r.stderr.strip()}")
    offset = float(start or 0.0)
    ts = [round(offset + float(m.group(1)), 2) for m in SHOWINFO_TS_RE.finditer(r.stderr)]
    files = sorted(out_dir.glob("frame_*.jpg"))
    return [
        {"index": i, "timestamp": ts[i] if i < len(ts) else offset,
         "path": str(p), "reason": "keyframe"}
        for i, p in enumerate(files)
    ]


# ---------------------------------------------------------------- dedup
def _thumbs(paths: list[Path]) -> list[bytes]:
    if not paths:
        return []
    m = re.match(r"(.*?)(\d+)(\.[A-Za-z0-9]+)$", paths[0].name)
    if m is None:
        return []
    prefix, digits, ext = m.group(1), m.group(2), m.group(3)
    pattern = str(paths[0].parent / f"{prefix}%0{len(digits)}d{ext}")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error",
           "-start_number", str(int(digits)), "-i", pattern,
           "-vf", f"scale={DEDUP_THUMB}:{DEDUP_THUMB},format=gray", "-f", "rawvideo", "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        return []
    chunk = DEDUP_THUMB * DEDUP_THUMB
    data = r.stdout
    if len(data) != chunk * len(paths):
        return []
    return [data[i * chunk:(i + 1) * chunk] for i in range(len(paths))]


def _delta(a: bytes, b: bytes) -> float:
    if not a or len(a) != len(b):
        return float("inf")
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def dedupe(candidates: list[dict], threshold: float = DEDUP_THRESHOLD):
    """Greedily drop frames near-identical (luma) to the last kept one.

    Fail-open: if thumbnails can't be produced, return candidates unchanged.
    Note: a chroma-sensitive variant is a possible future option; the default
    is grayscale luma, which is cheap and catches held slides / static shots.
    """
    if len(candidates) <= 1:
        return candidates, 0
    thumbs = _thumbs([Path(c["path"]) for c in candidates])
    if len(thumbs) != len(candidates):
        return candidates, 0
    kept = [candidates[0]]
    last = thumbs[0]
    dropped = []
    for cand, thumb in zip(candidates[1:], thumbs[1:]):
        if _delta(thumb, last) <= threshold:
            dropped.append(cand)
        else:
            kept.append(cand)
            last = thumb
    for cand in dropped:
        try:
            Path(cand["path"]).unlink()
        except OSError:
            pass
    for i, f in enumerate(kept):
        f["index"] = i
    return kept, len(dropped)


def _even_indices(count: int, n: int) -> list[int]:
    if n >= count:
        return list(range(count))
    if n <= 1:
        return [0]
    return [round(i * (count - 1) / (n - 1)) for i in range(n)]


def _even_sample(candidates: list[dict], n: int):
    selected = [candidates[i] for i in _even_indices(len(candidates), n)]
    keep = {s["path"] for s in selected}
    for cand in candidates:
        if cand["path"] not in keep:
            try:
                Path(cand["path"]).unlink()
            except OSError:
                pass
    for i, f in enumerate(selected):
        f["index"] = i
    return selected


# ---------------------------------------------------------------- cues
def parse_timestamps(value) -> list[float]:
    if not value:
        return []
    out = []
    for tok in str(value).split(","):
        tok = tok.strip()
        if not tok:
            continue
        sec = parse_time(tok)
        if sec is not None:
            out.append(float(sec))
    return sorted(set(out))


def _extract_cues(video_path, out_dir, timestamps, *, resolution, max_frames, start, end):
    _require_ffmpeg()
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("cue_*.jpg"):
        old.unlink()
    lo = float(start or 0.0)
    hi = float(end) if end is not None else float("inf")
    requested = sorted(set(round(float(t), 2) for t in timestamps))
    in_window = [t for t in requested if lo <= t <= hi]
    dropped = len(requested) - len(in_window)
    if max_frames is not None and len(in_window) > max_frames:
        in_window = [in_window[i] for i in _even_indices(len(in_window), max_frames)]
    out = []
    for t in in_window:
        path = out_dir / f"cue_{len(out):04d}.jpg"
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
               "-ss", f"{t:.3f}", "-i", _abs(video_path), "-frames:v", "1",
               "-vf", _scale(resolution), "-q:v", "4", str(path)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0 and path.exists():
            out.append({"index": len(out), "timestamp": t, "path": str(path), "reason": "cue"})
    return out, dropped


def merge_frames(primary: list[dict], pinned: list[dict]) -> list[dict]:
    merged = sorted([*primary, *pinned], key=lambda f: f["timestamp"])
    for i, f in enumerate(merged):
        f["index"] = i
    return merged


# ---------------------------------------------------------------- public API
def extract(video_path, out_dir, *, detail, resolution=512, max_frames, fps=None,
            fps_ceiling=DEFAULT_FPS_CEILING, start=None, end=None,
            timestamps=None, dedup=True):
    out_dir = Path(out_dir)
    start = parse_time(start) if not isinstance(start, (int, float, type(None))) else start
    end = parse_time(end) if not isinstance(end, (int, float, type(None))) else end
    focused = start is not None or end is not None

    cue_frames: list[dict] = []
    cues_dropped = 0
    cue_list = parse_timestamps(timestamps) if timestamps else []
    if cue_list:
        cue_frames, cues_dropped = _extract_cues(
            video_path, out_dir, cue_list, resolution=resolution,
            max_frames=max_frames, start=start, end=end)

    if detail == "transcript":
        merged = merge_frames([], cue_frames) if cue_frames else []
        return merged, {"engine": "cues" if cue_frames else "none",
                        "candidate_count": len(cue_frames), "selected_count": len(merged),
                        "deduped_count": 0, "fallback": False, "cues_dropped": cues_dropped}

    detail_budget = None if max_frames is None else max(0, max_frames - len(cue_frames))

    frames: list[dict] = []
    meta = {"engine": "none", "candidate_count": 0, "selected_count": 0,
            "deduped_count": 0, "fallback": False, "cues_dropped": cues_dropped}

    if detail_budget != 0:
        if detail == "efficient":
            frames, meta = _run_keyframe(video_path, out_dir, resolution=resolution,
                                         max_frames=detail_budget, start=start, end=end,
                                         dedup=dedup, fps_ceiling=fps_ceiling)
        else:  # balanced / thorough
            frames, meta = _run_scene(video_path, out_dir, resolution=resolution,
                                      max_frames=detail_budget, start=start, end=end,
                                      dedup=dedup, fps_ceiling=fps_ceiling, focused=focused)
        meta["cues_dropped"] = cues_dropped

    if cue_frames:
        frames = merge_frames(frames, cue_frames)
        meta["selected_count"] = len(frames)
    return frames, meta


def _run_scene(video_path, out_dir, *, resolution, max_frames, start, end,
               dedup, fps_ceiling, focused):
    scene = _scene_candidates(video_path, out_dir, resolution=resolution, start=start, end=end)
    if len(scene) >= SCENE_MIN_FRAMES:
        deduped, ndrop = (dedupe(scene) if dedup else (scene, 0))
        cap = len(deduped) if max_frames is None else max_frames
        selected = _even_sample(deduped, cap)
        return selected, {"engine": "scene", "candidate_count": len(scene),
                          "deduped_count": ndrop, "selected_count": len(selected),
                          "fallback": False}
    meta_probe = _probe_duration(video_path)
    eff_start = float(start or 0.0)
    eff_end = float(end) if end is not None else meta_probe
    eff_dur = max(0.0, eff_end - eff_start)
    budget = 100 if max_frames is None else max_frames
    fps, _ = (auto_fps_focus if focused else auto_fps)(eff_dur, budget, fps_ceiling)
    frames = _uniform(video_path, out_dir, fps=fps, resolution=resolution,
                      max_frames=budget, start=start, end=end)
    ndrop = 0
    if dedup:
        frames, ndrop = dedupe(frames)
    return frames, {"engine": "uniform", "candidate_count": len(scene),
                    "deduped_count": ndrop, "selected_count": len(frames), "fallback": True}


def _run_keyframe(video_path, out_dir, *, resolution, max_frames, start, end,
                  dedup, fps_ceiling):
    cap = 50 if max_frames is None else max_frames
    candidates = _keyframe_candidates(video_path, out_dir, resolution=resolution,
                                      start=start, end=end)
    if len(candidates) < KEYFRAME_MIN:
        for c in candidates:
            try:
                Path(c["path"]).unlink()
            except OSError:
                pass
        dur = _probe_duration(video_path)
        eff_start = float(start or 0.0)
        eff_end = float(end) if end is not None else dur
        eff_dur = max(0.0, eff_end - eff_start)
        fps, _ = auto_fps(eff_dur, cap, fps_ceiling)
        frames = _uniform(video_path, out_dir, fps=fps, resolution=resolution,
                          max_frames=cap, start=start, end=end)
        ndrop = 0
        if dedup:
            frames, ndrop = dedupe(frames)
        return frames, {"engine": "uniform", "candidate_count": len(candidates),
                        "deduped_count": ndrop, "selected_count": len(frames), "fallback": True}
    deduped, ndrop = (dedupe(candidates) if dedup else (candidates, 0))
    real_cap = len(deduped) if max_frames is None else cap
    selected = _even_sample(deduped, real_cap)
    return selected, {"engine": "keyframe", "candidate_count": len(candidates),
                      "deduped_count": ndrop, "selected_count": len(selected), "fallback": False}


def _probe_duration(video_path) -> float:
    """Local duration lookup without importing probe.py (avoids a cycle)."""
    if shutil.which("ffprobe") is None:
        return 0.0
    r = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", _abs(video_path)],
        capture_output=True, text=True)
    if r.returncode != 0:
        return 0.0
    return float(json.loads(r.stdout or "{}").get("format", {}).get("duration") or 0.0)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: frames.py <video> <out-dir> [--detail X --resolution W "
              "--max-frames N --start T --end T --fps F --no-dedup --allow-fast]", file=sys.stderr)
        raise SystemExit(2)
    video, out = sys.argv[1], Path(sys.argv[2])
    a = sys.argv[3:]
    detail = "balanced"
    resolution, max_frames = 512, None
    start = end = fps = None
    dedup = True
    ceiling = DEFAULT_FPS_CEILING
    i = 0
    while i < len(a):
        if a[i] == "--detail":
            detail = a[i + 1]; i += 2
        elif a[i] == "--resolution":
            resolution = int(a[i + 1]); i += 2
        elif a[i] == "--max-frames":
            max_frames = int(a[i + 1]); i += 2
        elif a[i] == "--start":
            start = a[i + 1]; i += 2
        elif a[i] == "--end":
            end = a[i + 1]; i += 2
        elif a[i] == "--fps":
            fps = float(a[i + 1]); i += 2
        elif a[i] == "--no-dedup":
            dedup = False; i += 1
        elif a[i] == "--allow-fast":
            ceiling = FAST_FPS_CEILING; i += 1
        else:
            i += 1
    if max_frames is None:
        max_frames = {"efficient": 50, "balanced": 100, "thorough": None,
                      "transcript": None}.get(detail, 100)
    frames, meta = extract(video, out, detail=detail, resolution=resolution,
                           max_frames=max_frames, fps=fps, fps_ceiling=ceiling,
                           start=start, end=end, dedup=dedup)
    print(json.dumps({"meta": meta, "frames": frames}, indent=2))
