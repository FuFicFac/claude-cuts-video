#!/usr/bin/env python3
"""Dependency inspector — reports capabilities, installs NOTHING.

Never installs a package or a Whisper model. Never makes yt-dlp mandatory for
local-file analysis. Reports only key *presence*, never a key value.
"""
from __future__ import annotations

import json
import platform
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from transcribe import cached_models, cloud_key  # noqa: E402


def _local_engine() -> str | None:
    if shutil.which("whisper-cli") or shutil.which("whisper-cpp"):
        return "whisper.cpp"
    if shutil.which("whisper"):
        return "openai-whisper"
    return None


def report() -> dict:
    ff = shutil.which("ffmpeg") is not None
    fp = shutil.which("ffprobe") is not None
    yt = shutil.which("yt-dlp") is not None
    engine = _local_engine()
    models = cached_models()
    flat_models = models["openai-whisper"] + [Path(p).name for p in models["whisper.cpp"]]
    backend, _key = cloud_key()

    can_transcribe_local = engine is not None and bool(flat_models)
    caps = {
        "can_watch_local": ff and fp,
        "can_watch_urls": ff and fp and yt,
        "can_transcribe_local": can_transcribe_local,
        "can_transcribe_cloud": backend is not None,
    }

    macos = platform.system() == "Darwin"
    gaps = []
    if not ff or not fp:
        gaps.append({"what": "ffmpeg/ffprobe", "why": "required to read any video",
                     "fix": "brew install ffmpeg" if macos else "apt install ffmpeg (or dnf)"})
    if not yt:
        gaps.append({"what": "yt-dlp", "why": "needed only for URL sources (not local files)",
                     "fix": "brew install yt-dlp" if macos else "pipx install yt-dlp"})
    if not can_transcribe_local and backend is None:
        gaps.append({"what": "a transcription backend",
                     "why": "no cached local Whisper model and no cloud key — captions still work",
                     "fix": "pipx install openai-whisper && whisper --model base.en <file>  "
                            "(one-time model download, with your consent), or set GROQ_API_KEY"})

    return {
        "ffmpeg": ff, "ffprobe": fp, "yt_dlp": yt,
        "local_whisper_engine": engine,
        "cached_whisper_models": flat_models,
        "cloud_key": backend,
        "capabilities": caps,
        "gaps": gaps,
    }


def main() -> int:
    r = report()
    caps = r["capabilities"]
    print("Watch, with Claude — capability check")
    print(f"  ffmpeg: {r['ffmpeg']}   ffprobe: {r['ffprobe']}   yt-dlp: {r['yt_dlp']}")
    print(f"  local whisper: {r['local_whisper_engine'] or 'none'} "
          f"(cached models: {', '.join(r['cached_whisper_models']) or 'none'})")
    print(f"  cloud key: {r['cloud_key'] or 'none'}")
    print("  capabilities:")
    for k, v in caps.items():
        print(f"    {'✓' if v else '·'} {k}")
    if r["gaps"]:
        print("  gaps:")
        for g in r["gaps"]:
            print(f"    - {g['what']}: {g['why']}")
            print(f"        fix: {g['fix']}")

    if not caps["can_watch_local"]:
        return 2
    if not (caps["can_watch_urls"] and (caps["can_transcribe_local"] or caps["can_transcribe_cloud"])):
        return 3
    return 0


if __name__ == "__main__":
    if "--json" in sys.argv:
        print(json.dumps(report(), indent=2))
        raise SystemExit(0)
    raise SystemExit(main())
