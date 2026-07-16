#!/usr/bin/env python3
"""Measured signal analysis via single-pass ffmpeg detectors.

These are the ONLY features allowed to assert black/dropped frames, frozen
video, or dead air — the frame+transcript layer must not claim those. All times
are absolute source seconds. Fail-open: a detector that errors returns [].
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

_BLACK_RE = re.compile(r"black_start:([0-9.]+).*?black_end:([0-9.]+)", re.S)
_FREEZE_START_RE = re.compile(r"freeze_start:\s*([0-9.]+)")
_FREEZE_END_RE = re.compile(r"freeze_end:\s*([0-9.]+)")
_SIL_START_RE = re.compile(r"silence_start:\s*(-?[0-9.]+)")
_SIL_END_RE = re.compile(r"silence_end:\s*([0-9.]+)")


def _abs(p) -> str:
    return str(Path(p).expanduser().resolve())


def _run(video_path: str, vf_or_af: list[str]) -> str:
    if shutil.which("ffmpeg") is None:
        return ""
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", _abs(video_path),
           *vf_or_af, "-f", "null", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.stderr or ""


def black_frames(video_path: str, *, min_dur: float = 0.1) -> list[dict]:
    try:
        err = _run(video_path, ["-vf", f"blackdetect=d={min_dur}:pix_th=0.10", "-an"])
        return [{"start": round(float(a), 2), "end": round(float(b), 2),
                 "dur": round(float(b) - float(a), 2)} for a, b in _BLACK_RE.findall(err)]
    except Exception:
        return []


def frozen_frames(video_path: str, *, noise: float = 0.003, dur: float = 2.0) -> list[dict]:
    try:
        err = _run(video_path, ["-vf", f"freezedetect=n={noise}:d={dur}", "-an"])
        starts = [float(x) for x in _FREEZE_START_RE.findall(err)]
        ends = [float(x) for x in _FREEZE_END_RE.findall(err)]
        out = []
        for i, s in enumerate(starts):
            e = ends[i] if i < len(ends) else s
            out.append({"start": round(s, 2), "end": round(e, 2), "dur": round(e - s, 2)})
        return out
    except Exception:
        return []


def silences(video_path: str, *, noise_db: int = -30, min_dur: float = 0.5) -> list[dict]:
    try:
        err = _run(video_path, ["-af", f"silencedetect=noise={noise_db}dB:d={min_dur}", "-vn"])
        starts = [max(0.0, float(x)) for x in _SIL_START_RE.findall(err)]
        ends = [float(x) for x in _SIL_END_RE.findall(err)]
        out = []
        for i, s in enumerate(starts):
            e = ends[i] if i < len(ends) else s
            out.append({"start": round(s, 2), "end": round(e, 2), "dur": round(e - s, 2)})
        return out
    except Exception:
        return []


def analyze(video_path: str, *, want_black=True, want_freeze=True, want_silence=True,
            silence_db: int = -30, min_silence: float = 0.5) -> dict:
    return {
        "black": black_frames(video_path) if want_black else [],
        "frozen": frozen_frames(video_path) if want_freeze else [],
        "silence": silences(
            video_path, noise_db=silence_db, min_dur=min_silence) if want_silence else [],
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: analyze.py <video>", file=sys.stderr)
        raise SystemExit(2)
    print(json.dumps(analyze(sys.argv[1]), indent=2))
