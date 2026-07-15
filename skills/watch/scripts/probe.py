#!/usr/bin/env python3
"""Probe video metadata via ffprobe.

No `--` is passed to ffprobe (ffmpeg's family does not honor it as an
end-of-options marker); paths are resolved to absolute instead, which is the
real protection against a path being read as a flag.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def _fps_from_rate(rate: str | None) -> float | None:
    if not rate or rate in ("0/0", "N/A"):
        return None
    try:
        num, _, den = rate.partition("/")
        d = float(den) if den else 0.0
        return round(float(num) / d, 3) if d else None
    except (ValueError, ZeroDivisionError):
        return None


def probe(video_path: str) -> dict:
    if shutil.which("ffprobe") is None:
        raise SystemExit("ffprobe not found. Run doctor.py.")

    abs_path = str(Path(video_path).expanduser().resolve())
    result = subprocess.run(
        [
            "ffprobe",
            "-v", "quiet",
            "-print_format", "json",
            "-show_format",
            "-show_streams",
            abs_path,
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise SystemExit(f"ffprobe failed: {result.stderr.strip()}")

    data = json.loads(result.stdout or "{}")
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    has_audio = any(s.get("codec_type") == "audio" for s in streams)

    duration = float(fmt.get("duration") or video.get("duration") or 0.0)
    return {
        "duration": duration,
        "width": video.get("width"),
        "height": video.get("height"),
        "codec": video.get("codec_name"),
        "has_audio": has_audio,
        "fps": _fps_from_rate(video.get("avg_frame_rate")),
    }


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: probe.py <video-path>", file=sys.stderr)
        raise SystemExit(2)
    print(json.dumps(probe(sys.argv[1]), indent=2))
