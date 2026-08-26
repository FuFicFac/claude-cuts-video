#!/usr/bin/env python3
"""Build a linked multi-source timeline through DaVinci Resolve's scripting API.

Use this for combined selects/stringouts that reuse source files. Resolve's
one-step FCP7 XML import can fail media discovery or collapse repeated uses of
the same source. This script preloads unique media, then appends every CSV row
individually and verifies the resulting timeline before saving the project.
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import Counter
from pathlib import Path


DEFAULT_RESOLVE_MODULES = Path(
    "/Library/Application Support/Blackmagic Design/"
    "DaVinci Resolve/Developer/Scripting/Modules"
)
REQUIRED_COLUMNS = {"source_file", "source_in", "source_out"}


def parse_time(value: str) -> float:
    """Parse SS, MM:SS, or HH:MM:SS into seconds."""
    parts = value.strip().split(":")
    if not 1 <= len(parts) <= 3:
        raise ValueError(f"invalid time value: {value!r}")
    try:
        numbers = [float(part) for part in parts]
    except ValueError as exc:
        raise ValueError(f"invalid time value: {value!r}") from exc
    seconds = 0.0
    for number in numbers:
        seconds = seconds * 60 + number
    return seconds


def read_selects(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames or []
        missing = REQUIRED_COLUMNS - set(columns)
        if missing:
            raise ValueError(f"CSV is missing required columns: {', '.join(sorted(missing))}")
        rows = list(reader)
    if not rows:
        raise ValueError("CSV contains no selects")

    for number, row in enumerate(rows, start=2):
        row["source_file"] = row["source_file"].strip()
        row["source_in"] = row["source_in"].strip()
        row["source_out"] = row["source_out"].strip()
        if not row["source_file"]:
            raise ValueError(f"row {number}: source_file is empty")
        start = parse_time(row["source_in"])
        end = parse_time(row["source_out"])
        if end <= start:
            raise ValueError(f"row {number}: source_out must be after source_in")
        if row.get("sequence_in"):
            parse_time(row["sequence_in"])
    return rows, columns


def locate_sources(rows: list[dict[str, str]], roots: list[Path]) -> dict[str, Path]:
    names = sorted({row["source_file"].strip() for row in rows})
    found: dict[str, Path] = {}
    for name in names:
        matches = [(root / name) for root in roots if (root / name).exists()]
        if not matches:
            raise ValueError(
                f"media not found: {name}. Put a copy or symlink directly under a --media-root."
            )
        resolved = {path.resolve() for path in matches}
        if len(resolved) > 1:
            locations = ", ".join(str(path) for path in matches)
            raise ValueError(f"ambiguous media filename {name}: {locations}")
        found[name] = matches[0]
    return found


def marker_rows(rows: list[dict[str, str]], columns: list[str]) -> list[dict[str, str]]:
    if "voiceover_purpose" not in columns:
        return []
    return [
        row
        for row in rows
        if row.get("voiceover_purpose", "").strip() and row.get("sequence_in", "").strip()
    ]


def get_resolve():
    modules = Path(os.environ.get("RESOLVE_SCRIPT_API", DEFAULT_RESOLVE_MODULES))
    if modules.name != "Modules":
        modules = modules / "Modules"
    sys.path.insert(0, str(modules))
    try:
        import DaVinciResolveScript as dvr
    except ImportError as exc:
        raise SystemExit(
            f"Could not import DaVinciResolveScript ({exc}). "
            "Is DaVinci Resolve installed at the standard path?"
        )
    resolve = dvr.scriptapp("Resolve")
    if resolve is None:
        raise SystemExit(
            "Could not connect to DaVinci Resolve. Start Resolve and enable "
            "Preferences > System > General > External scripting using: Local."
        )
    # Timeline API calls are flaky on the Cut page — normalize to Edit so the
    # user's current page never matters (confirmed 2026-08-25).
    try:
        resolve.OpenPage("edit")
    except Exception:
        pass
    return resolve


def all_pool_clips(folder) -> list:
    clips = list(folder.GetClipList() or [])
    for child in folder.GetSubFolderList() or []:
        clips.extend(all_pool_clips(child))
    return clips


def index_pool_clips(folder, required_names: set[str]) -> dict[str, object]:
    matches: dict[str, list] = {}
    for clip in all_pool_clips(folder):
        file_path = clip.GetClipProperty("File Path")
        if not file_path:
            continue
        name = Path(file_path).name
        if name in required_names:
            matches.setdefault(name, []).append(clip)
    duplicates = {}
    for name, clips in matches.items():
        real_paths = {
            os.path.realpath(clip.GetClipProperty("File Path"))
            for clip in clips
        }
        if len(real_paths) > 1:
            duplicates[name] = clips
    if duplicates:
        names = ", ".join(sorted(duplicates))
        raise SystemExit(f"Media Pool contains ambiguous duplicate filenames: {names}")
    return {name: clips[0] for name, clips in matches.items()}


def healthy_timeline(timeline, expected_video: int, expected_audio: int | None, markers: int):
    video = timeline.GetItemListInTrack("video", 1) or []
    audio = timeline.GetItemListInTrack("audio", 1) or []
    linked = all(item.GetMediaPoolItem() is not None for item in video + audio)
    audio_ok = expected_audio is None or len(audio) == expected_audio
    marker_count = len(timeline.GetMarkers() or {})
    return (
        len(video) == expected_video
        and audio_ok
        and linked
        and marker_count == markers
    ), len(video), len(audio), marker_count


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build and verify a multi-source Resolve timeline from a selects CSV."
    )
    parser.add_argument("selects_csv", type=Path)
    parser.add_argument(
        "--media-root",
        action="append",
        required=True,
        type=Path,
        help="Folder containing source files or symlinks directly under it; repeat as needed.",
    )
    parser.add_argument("--timeline-name", required=True)
    parser.add_argument("--timeline-fps", type=float, default=24000 / 1001)
    parser.add_argument("--project-name", help="Fail unless this Resolve project is open.")
    parser.add_argument(
        "--expected-audio-count",
        type=int,
        help="Optional exact audio-item count; omit for silent or mixed media.",
    )
    parser.add_argument(
        "--preflight-only",
        action="store_true",
        help="Validate the CSV and media paths without connecting to Resolve.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    try:
        rows, columns = read_selects(args.selects_csv)
        sources = locate_sources(rows, args.media_root)
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc))

    markers = marker_rows(rows, columns)
    repeated = sum(count - 1 for count in Counter(row["source_file"] for row in rows).values())
    print(
        f"Preflight: {len(rows)} selects, {len(sources)} unique sources, "
        f"{repeated} repeated uses, {len(markers)} markers"
    )
    if args.preflight_only:
        print("PASS: CSV and media paths are valid; live Resolve verification was not run.")
        return 0

    resolve = get_resolve()
    manager = resolve.GetProjectManager()
    project = manager.GetCurrentProject()
    if project is None:
        raise SystemExit("No DaVinci Resolve project is open.")
    if args.project_name and project.GetName() != args.project_name:
        raise SystemExit(
            f"Wrong Resolve project: expected {args.project_name!r}, got {project.GetName()!r}."
        )

    pool = project.GetMediaPool()
    root_folder = pool.GetRootFolder()
    required_names = set(sources)
    by_name = index_pool_clips(root_folder, required_names)
    missing = sorted(required_names - set(by_name))
    if missing:
        created = resolve.GetMediaStorage().AddItemListToMediaPool(
            [str(sources[name]) for name in missing]
        ) or []
        if len(created) != len(missing):
            raise SystemExit(f"Resolve imported {len(created)} of {len(missing)} sources.")
        by_name = index_pool_clips(root_folder, required_names)
    still_missing = sorted(required_names - set(by_name))
    if still_missing:
        raise SystemExit(f"Resolve Media Pool is still missing: {', '.join(still_missing)}")

    for index in range(1, project.GetTimelineCount() + 1):
        timeline = project.GetTimelineByIndex(index)
        if timeline.GetName() != args.timeline_name:
            continue
        ok, video_count, audio_count, marker_count = healthy_timeline(
            timeline, len(rows), args.expected_audio_count, len(markers)
        )
        if not ok:
            raise SystemExit(
                f"Timeline already exists but failed verification: {args.timeline_name!r} "
                f"(video={video_count}, audio={audio_count}, markers={marker_count})."
            )
        project.SetCurrentTimeline(timeline)
        if not manager.SaveProject():
            raise SystemExit("Timeline passed, but Resolve did not confirm that the project saved.")
        print(f"PASS: reused verified timeline {args.timeline_name!r}")
        return 0

    timeline = pool.CreateEmptyTimeline(args.timeline_name)
    if timeline is None:
        raise SystemExit("Resolve could not create the timeline.")
    project.SetCurrentTimeline(timeline)

    for number, row in enumerate(rows, start=1):
        clip = by_name[row["source_file"]]
        try:
            source_fps = float(clip.GetClipProperty("FPS"))
        except (TypeError, ValueError):
            source_fps = 0.0
        if source_fps <= 0:
            raise SystemExit(f"Resolve did not report a valid FPS for {row['source_file']}.")
        start = round(parse_time(row["source_in"]) * source_fps)
        end = max(start + 1, round(parse_time(row["source_out"]) * source_fps))
        appended = pool.AppendToTimeline(
            [{"mediaPoolItem": clip, "startFrame": start, "endFrame": end}]
        )
        if not appended:
            raise SystemExit(f"Resolve could not append select {number}: {row['source_file']}")

    for row in markers:
        frame = round(parse_time(row["sequence_in"]) * args.timeline_fps)
        purpose = row["voiceover_purpose"].strip()
        note = row.get("voiceover_draft", "").strip()
        if not timeline.AddMarker(frame, "Blue", f"VO - {purpose}", note, 1, ""):
            raise SystemExit(f"Resolve could not add marker at {row['sequence_in']}: {purpose}")

    ok, video_count, audio_count, marker_count = healthy_timeline(
        timeline, len(rows), args.expected_audio_count, len(markers)
    )
    if not ok:
        raise SystemExit(
            "Timeline failed post-build verification: "
            f"video={video_count}/{len(rows)}, audio={audio_count}, "
            f"markers={marker_count}/{len(markers)}."
        )
    if not manager.SaveProject():
        raise SystemExit("Timeline passed, but Resolve did not confirm that the project saved.")

    print("PASS: Resolve timeline is linked and saved")
    print(f"Project: {project.GetName()}")
    print(f"Timeline: {timeline.GetName()}")
    print(f"Video edits: {video_count}")
    print(f"Audio edits: {audio_count}")
    print(f"Markers: {marker_count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

