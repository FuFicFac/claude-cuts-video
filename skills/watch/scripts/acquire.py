#!/usr/bin/env python3
"""Acquire media: download a URL via yt-dlp, or resolve a local file.

yt-dlp gets `--` before the user URL (it honors it). Local paths are resolved
to absolute. Captions (VTT) and metadata are pulled alongside video/audio.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi", ".flv", ".wmv"}
AUDIO_EXTS = {".m4a", ".mp3", ".opus", ".webm", ".ogg", ".aac", ".wav"}

_SUB_FLAGS = [
    "--write-subs", "--write-auto-subs",
    "--sub-langs", "en.*,en",
    "--sub-format", "vtt", "--convert-subs", "vtt",
]


def is_url(source: str) -> bool:
    if not source or source.startswith("-"):
        return False
    parsed = urlparse(source)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def _is_youtube_url(source: str) -> bool:
    """Return True only for normal public YouTube hostnames."""
    host = (urlparse(source).hostname or "").lower().rstrip(".")
    return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")


def resolve_local(path: str) -> dict:
    p = Path(path).expanduser().resolve()
    if not p.exists():
        raise SystemExit(f"File not found: {p}")
    if p.suffix.lower() not in VIDEO_EXTS:
        print(f"[watch] warning: {p.suffix} is not a known video extension, proceeding anyway",
              file=sys.stderr)
    return {"video_path": str(p), "audio_path": None, "subtitle_path": None,
            "info": {"title": p.name, "uploader": None, "duration": None, "url": str(p)},
            "downloaded": False}


def _pick(out_dir: Path, exts: set[str]) -> Path | None:
    for cand in sorted(out_dir.glob("video.*")):
        if cand.suffix.lower() in exts:
            return cand
    return None


def _pick_subtitle(out_dir: Path) -> Path | None:
    cands = sorted(out_dir.glob("video*.vtt"))
    if not cands:
        return None
    preferred = [c for c in cands if any(m in c.name for m in (".en.", ".en-US.", ".en-GB.", ".en-orig."))]
    return preferred[0] if preferred else cands[0]


def _read_info(info_path: Path, url: str) -> dict:
    if not info_path.exists():
        return {"title": None, "uploader": None, "duration": None, "url": url}
    try:
        raw = json.loads(info_path.read_text(encoding="utf-8"))
        return {"title": raw.get("title"),
                "uploader": raw.get("uploader") or raw.get("channel"),
                "duration": raw.get("duration"),
                "url": raw.get("webpage_url") or url}
    except Exception as exc:
        print(f"[watch] info.json parse failed: {exc}", file=sys.stderr)
        return {"title": None, "uploader": None, "duration": None, "url": url}


def _require_ytdlp() -> None:
    if shutil.which("yt-dlp") is None:
        raise SystemExit("yt-dlp not found. Run doctor.py.")


def _run_ytdlp(cmd: list[str]) -> None:
    subprocess.run(cmd, stdout=sys.stderr, stderr=sys.stderr)


def _clean_partial_downloads(out_dir: Path) -> None:
    """Remove only incomplete yt-dlp state before a controlled retry."""
    for pattern in ("video*.part", "video*.ytdl"):
        for path in out_dir.glob(pattern):
            path.unlink(missing_ok=True)


def _retry_notice() -> None:
    print(
        "[watch] primary YouTube acquisition produced no usable output; "
        "retrying with the public Android client…",
        file=sys.stderr,
    )


def acquire(source: str, out_dir: Path, *, want_video: bool, audio_only: bool = False) -> dict:
    out_dir = Path(out_dir)
    if not is_url(source):
        return resolve_local(source)

    _require_ytdlp()
    out_dir.mkdir(parents=True, exist_ok=True)
    template = str(out_dir / "video.%(ext)s")
    base = ["yt-dlp", "--write-info-json", *_SUB_FLAGS,
            "--no-playlist", "--ignore-errors", "-o", template]

    if not want_video:
        cmd = ["yt-dlp", "--skip-download", "--write-info-json", *_SUB_FLAGS,
               "--no-playlist", "--ignore-errors", "-o", template, "--", source]
        _run_ytdlp(cmd)
        if (_is_youtube_url(source)
                and not (out_dir / "video.info.json").exists()
                and _pick_subtitle(out_dir) is None):
            _clean_partial_downloads(out_dir)
            _retry_notice()
            fallback = ["yt-dlp", "--extractor-args", "youtube:player_client=android",
                        "--skip-download", "--write-info-json", *_SUB_FLAGS,
                        "--no-playlist", "--ignore-errors", "-o", template, "--", source]
            _run_ytdlp(fallback)
        return {"video_path": None, "audio_path": None,
                "subtitle_path": _sub_or_none(out_dir),
                "info": _read_info(out_dir / "video.info.json", source),
                "downloaded": False}

    if audio_only:
        cmd = base + ["-f", "ba/bestaudio", "--", source]
        _run_ytdlp(cmd)
        audio = _pick(out_dir, AUDIO_EXTS)
        if audio is None and _is_youtube_url(source):
            _clean_partial_downloads(out_dir)
            _retry_notice()
            fallback = ["yt-dlp", "--extractor-args", "youtube:player_client=android",
                        "--write-info-json", *_SUB_FLAGS, "--no-playlist",
                        "--ignore-errors", "-o", template,
                        "-f", "ba/bestaudio/best", "--", source]
            _run_ytdlp(fallback)
            audio = _pick(out_dir, AUDIO_EXTS)
        if audio is None:
            raise SystemExit(f"yt-dlp produced no audio file in {out_dir}")
        return {"video_path": None, "audio_path": str(audio),
                "subtitle_path": _sub_or_none(out_dir),
                "info": _read_info(out_dir / "video.info.json", source),
                "downloaded": True}

    cmd = base + ["-N", "8", "-f", "bv*[height<=720]+ba/b[height<=720]/bv+ba/b",
                  "--merge-output-format", "mp4", "--", source]
    _run_ytdlp(cmd)
    video = _pick(out_dir, VIDEO_EXTS)
    if video is None and _is_youtube_url(source):
        _clean_partial_downloads(out_dir)
        _retry_notice()
        fallback = ["yt-dlp", "--extractor-args", "youtube:player_client=android",
                    "--write-info-json", *_SUB_FLAGS, "--no-playlist",
                    "--ignore-errors", "-o", template,
                    "-f", "best[height<=720]/best", "--", source]
        _run_ytdlp(fallback)
        video = _pick(out_dir, VIDEO_EXTS)
    if video is None:
        raise SystemExit(f"yt-dlp did not produce a video file in {out_dir}")
    return {"video_path": str(video), "audio_path": None,
            "subtitle_path": _sub_or_none(out_dir),
            "info": _read_info(out_dir / "video.info.json", source),
            "downloaded": True}


def _sub_or_none(out_dir: Path):
    sub = _pick_subtitle(out_dir)
    return str(sub) if sub else None


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: acquire.py <source> <out-dir> [--audio-only] [--no-video]", file=sys.stderr)
        raise SystemExit(2)
    want_video = "--no-video" not in sys.argv
    audio_only = "--audio-only" in sys.argv
    print(json.dumps(acquire(sys.argv[1], Path(sys.argv[2]),
                             want_video=want_video, audio_only=audio_only), indent=2))
