#!/usr/bin/env python3
"""Generate a deterministic ~12s test video with scene cuts + audio.

Uses only ffmpeg synthetic sources — no network, no assets. Three visually
distinct 4s segments (so scene detection has cuts to find) plus a sine tone
(so has_audio is true).
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path


def make(out_path: str) -> str:
    if shutil.which("ffmpeg") is None:
        print("ffmpeg not found; cannot build fixture", file=sys.stderr)
        raise SystemExit(2)
    out = Path(out_path).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    fc = (
        "color=c=red:s=1280x720:d=4[a];"
        "testsrc=s=1280x720:d=4[b];"
        "color=c=blue:s=1280x720:d=4[c];"
        "[a][b][c]concat=n=3:v=1:a=0[v];"
        "sine=frequency=440:duration=12[aud]"
    )
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
           "-filter_complex", fc, "-map", "[v]", "-map", "[aud]",
           "-r", "24", "-pix_fmt", "yuv420p", "-c:v", "libx264",
           "-c:a", "aac", "-shortest", str(out)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not out.exists():
        print(f"fixture build failed: {r.stderr.strip()}", file=sys.stderr)
        raise SystemExit(1)
    print(str(out))
    return str(out)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: make_fixture.py <out.mp4>", file=sys.stderr)
        raise SystemExit(2)
    make(sys.argv[1])
