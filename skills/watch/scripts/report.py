#!/usr/bin/env python3
"""Build the Markdown report (stdout) and the --json sidecar from a context dict."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frames import format_time  # noqa: E402
from transcribe import format_transcript  # noqa: E402


def _range_lines(items: list[dict]) -> list[str]:
    return [f"  - {format_time(r['start'])}–{format_time(r['end'])} ({r.get('dur', 0):.1f}s)"
            for r in items]


def build_markdown(ctx: dict) -> str:
    info = ctx.get("info") or {}
    frames = ctx.get("frames") or []
    fmeta = ctx.get("frame_meta") or {}
    segs = ctx.get("segments") or []
    label = ctx.get("transcript_source") or "none"
    detail = ctx.get("detail", "balanced")
    duration = ctx.get("duration", 0.0)
    focused = ctx.get("focused", False)
    work = ctx.get("work_dir", "")
    L: list[str] = []

    title = info.get("title") or ctx.get("source", "video")
    L += [f"# watch: {title}", ""]
    L.append(f"- **Source:** {ctx.get('source', '')}")
    if info.get("uploader"):
        L.append(f"- **Uploader:** {info['uploader']}")
    L.append(f"- **Duration:** {format_time(duration)} ({duration:.1f}s)")
    if focused:
        L.append(f"- **Focus range:** {format_time(ctx.get('start') or 0)} → "
                 f"{format_time(ctx.get('end') or duration)}")
    L.append(f"- **Detail:** {detail}")
    if detail != "transcript":
        dropped = fmeta.get("deduped_count", 0)
        dnote = f", {dropped} near-dupe{'s' if dropped != 1 else ''} dropped" if dropped else ""
        L.append(f"- **Frames:** {len(frames)} selected from "
                 f"{fmeta.get('candidate_count', len(frames))} candidates "
                 f"({fmeta.get('engine', 'n/a')}{dnote})")
    else:
        L.append(f"- **Frames:** {len(frames)} (transcript detail)")
    if segs:
        L.append(f"- **Transcript:** {len(segs)} segments (via {label})")
    else:
        L.append("- **Transcript:** none available")

    if ctx.get("long_warning"):
        L += ["", f"> **Note:** {ctx['long_warning']}"]

    L += ["", "## Frames", ""]
    if frames:
        L.append(f"Frames live at: `{ctx.get('frames_dir', work)}`")
        L.append("Read each frame path below with the Read tool to view the image.")
        L.append("")
        for f in frames:
            L.append(f"- `{f['path']}` (t={format_time(f['timestamp'])}, reason={f.get('reason', 'selected')})")
    else:
        L.append("_No frames extracted._")

    analysis = ctx.get("analysis")
    if analysis is not None:
        L += ["", "## Signal analysis", ""]
        for key, human in (("black", "Black / dropped frames"),
                           ("frozen", "Frozen video"),
                           ("silence", "Silence / dead air")):
            items = analysis.get(key) or []
            if items:
                L.append(f"- **{human}:**")
                L += _range_lines(items)
            else:
                L.append(f"- **{human}:** none detected")

    L += ["", "## Transcript", ""]
    if segs:
        L.append(f"_Source: {label}._")
        L += ["", "```", format_transcript(segs), "```"]
    elif detail == "transcript":
        L.append("_No transcript available. Captions were missing and local Whisper was "
                 "unavailable. Re-run with `--detail balanced` for frames._")
    else:
        L.append("_No transcript available — proceeding with frames only. Enable local "
                 "Whisper (see `doctor.py`) or pass `--transcribe cloud` with a key._")

    L += ["", "---", f"_Work dir: `{work}` — delete when done._"]
    return "\n".join(L)


def build_json(ctx: dict) -> dict:
    return {
        "source": ctx.get("source"),
        "info": ctx.get("info"),
        "duration": ctx.get("duration"),
        "detail": ctx.get("detail"),
        "focused": ctx.get("focused"),
        "frames": ctx.get("frames"),
        "frame_meta": ctx.get("frame_meta"),
        "transcript_source": ctx.get("transcript_source"),
        "segments": ctx.get("segments"),
        "analysis": ctx.get("analysis"),
        "work_dir": ctx.get("work_dir"),
    }


if __name__ == "__main__":
    demo = {"source": "demo.mp4", "info": {"title": "Demo"}, "duration": 12.0,
            "detail": "balanced", "focused": False,
            "frames": [{"index": 0, "timestamp": 0.0, "path": "/tmp/f0.jpg", "reason": "first-frame"}],
            "frame_meta": {"engine": "scene", "candidate_count": 3, "deduped_count": 0},
            "segments": [{"start": 0.0, "end": 2.0, "text": "hello"}],
            "transcript_source": "captions", "work_dir": "/tmp/demo"}
    print(build_markdown(demo))
