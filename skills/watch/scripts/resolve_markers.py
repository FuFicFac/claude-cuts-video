#!/usr/bin/env python3
"""Add watch markers directly to the current DaVinci Resolve timeline.

This is the reliable Resolve path — it uses Resolve's scripting API instead of
an EDL import, so there is no import dialog, no offline clips, and no timecode
matching to fail. Markers land on whatever timeline is currently open.

Requires DaVinci Resolve running with External Scripting enabled:
  Preferences ▸ System ▸ General ▸ "External scripting using" = Local

Usage:
  python3 resolve_markers.py <report.json> [--types scene,silence,speech]
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from export import collect_markers, unique_frame_positions, _label, EDITOR_DEFAULT_TYPES  # noqa: E402

# Resolve marker color names (scripting API).
RESOLVE_COLOR = {
    "scene": "Blue", "speech": "Green", "silence": "Red",
    "black": "Yellow", "frozen": "Cyan",
}


def _bootstrap_paths() -> None:
    api = os.environ.get(
        "RESOLVE_SCRIPT_API",
        "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting")
    lib = os.environ.get(
        "RESOLVE_SCRIPT_LIB",
        "/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so")
    os.environ.setdefault("RESOLVE_SCRIPT_API", api)
    os.environ.setdefault("RESOLVE_SCRIPT_LIB", lib)
    mod = os.path.join(api, "Modules")
    if mod not in sys.path:
        sys.path.append(mod)


def get_resolve():
    _bootstrap_paths()
    try:
        import DaVinciResolveScript as dvr
    except ImportError as exc:
        raise SystemExit(f"Could not import DaVinciResolveScript ({exc}). "
                         "Is DaVinci Resolve installed at the standard path?")
    resolve = dvr.scriptapp("Resolve")
    if resolve is None:
        raise SystemExit(
            "Could not connect to DaVinci Resolve.\n"
            "  1) Resolve must be running.\n"
            "  2) Enable: Preferences ▸ System ▸ General ▸ 'External scripting using' = Local.")
    # Timeline API calls are flaky on the Cut page — normalize to Edit so the
    # user's current page never matters (confirmed 2026-08-25).
    try:
        resolve.OpenPage("edit")
    except Exception:
        pass
    return resolve


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: resolve_markers.py <report.json> [--types scene,silence,speech]", file=sys.stderr)
        return 2
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    types = EDITOR_DEFAULT_TYPES
    if "--types" in sys.argv:
        types = [t.strip() for t in sys.argv[sys.argv.index("--types") + 1].split(",") if t.strip()]

    resolve = get_resolve()
    project = resolve.GetProjectManager().GetCurrentProject()
    if project is None:
        raise SystemExit("No project open in Resolve.")
    timeline = project.GetCurrentTimeline()
    if timeline is None:
        raise SystemExit("No timeline open. Open the timeline with your video, then re-run.")

    try:
        fps = float(timeline.GetSetting("timelineFrameRate"))
    except Exception:
        fps = 0.0
    if not fps:
        fps = 24.0

    markers = collect_markers(report, types)
    positions = unique_frame_positions(markers, fps)

    added = skipped = 0
    for m, pos in zip(markers, positions):
        color = RESOLVE_COLOR.get(m["type"], "Blue")
        name = _label(m["type"], m["text"])
        dur = 1
        if m["end"] is not None:
            dur = max(1, round((float(m["end"]) - float(m["start"])) * fps))
        note = m.get("text", "") or ""
        if timeline.AddMarker(pos, color, name, note, dur):
            added += 1
        else:
            skipped += 1

    print(f"[resolve] added {added} markers to timeline '{timeline.GetName()}' "
          f"@ {fps:g}fps ({skipped} skipped, e.g. frame already occupied)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

