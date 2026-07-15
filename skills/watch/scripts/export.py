#!/usr/bin/env python3
"""Export a watch report.json into editor-ready marker formats.

Formats:
  xml           generic, well-indented markers XML (default; easy to parse/transform)
  resolve-edl   DaVinci Resolve marker EDL  (PRIMARY target — import onto a timeline)
  premiere-csv  Adobe Premiere Pro marker CSV
  fcpxml        Final Cut Pro / Resolve FCPXML markers (experimental)

Marker types come from the report: scene (scene-change/keyframe), speech
(transcript segment), silence (dead air), black, frozen. Editor exports default
to the useful editing set (scene, silence, speech); pass --types to change it.

See docs/EDITOR-INTEGRATION.md for how to import each format.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import xml.dom.minidom as minidom
from pathlib import Path
from xml.etree import ElementTree as ET

RESOLVE_COLORS = {
    "scene": "ResolveColorBlue",
    "speech": "ResolveColorGreen",
    "silence": "ResolveColorRed",
    "black": "ResolveColorYellow",
    "frozen": "ResolveColorCyan",
}
EDITOR_DEFAULT_TYPES = ["scene", "silence", "speech"]
ALL_TYPES = ["scene", "speech", "silence", "black", "frozen"]

# Characters legal in XML 1.0 are #x9, #xA, #xD, #x20-#xD7FF, #xE000-#xFFFD,
# #x10000-#x10FFFF. Whisper output can contain other control chars that would
# crash ElementTree serialization, so strip anything outside that set.
_XML_ILLEGAL = re.compile(
    "[^\x09\x0a\x0d\x20-퟿-�\U00010000-\U0010FFFF]")


def xml_safe(text: str) -> str:
    return _XML_ILLEGAL.sub("", text or "")


# ---------------------------------------------------------------- timecode
def tc_from_seconds(seconds: float, fps: float, base_frames: int = 0) -> str:
    fps_i = int(round(fps)) or 30
    frames = base_frames + int(round(max(0.0, float(seconds or 0)) * fps_i))
    f = frames % fps_i
    total_s = frames // fps_i
    s = total_s % 60
    m = (total_s // 60) % 60
    h = total_s // 3600
    return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"


def tc_from_frames(frames: int, fps: float) -> str:
    fps_i = int(round(fps)) or 30
    f = frames % fps_i
    total_s = frames // fps_i
    s = total_s % 60
    m = (total_s // 60) % 60
    h = total_s // 3600
    return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"


def frames_from_tc(tc: str, fps: float) -> int:
    fps_i = int(round(fps)) or 30
    h, m, s, f = (int(x) for x in tc.split(":"))
    return ((h * 3600 + m * 60 + s) * fps_i) + f


def unique_frame_positions(markers: list[dict], fps: float) -> list[int]:
    """Frame position for each marker, guaranteed strictly increasing so no two
    markers collide on the same frame (Resolve can't hold two markers per frame).
    Markers must already be sorted by start time."""
    fps_i = int(round(fps)) or 30
    positions: list[int] = []
    last = -1
    for m in markers:
        pos = int(round(float(m["start"]) * fps_i))
        if pos <= last:
            pos = last + 1
        last = pos
        positions.append(pos)
    return positions


# ---------------------------------------------------------------- collect
def _label(mtype: str, text: str) -> str:
    text = (text or "").strip().replace("\n", " ")
    if mtype == "scene":
        return "Scene"
    if mtype == "silence":
        return "Dead air"
    if mtype == "black":
        return "Black/dropped"
    if mtype == "frozen":
        return "Frozen"
    return (text[:57] + "…") if len(text) > 58 else (text or "Speech")


def collect_markers(report: dict, types: list[str]) -> list[dict]:
    out: list[dict] = []
    if "scene" in types:
        for fr in report.get("frames") or []:
            if fr.get("reason") in ("scene-change", "first-frame", "keyframe"):
                out.append({"type": "scene", "start": float(fr.get("timestamp", 0)),
                            "end": None, "text": ""})
    if "speech" in types:
        for seg in report.get("segments") or []:
            out.append({"type": "speech", "start": float(seg.get("start", 0)),
                        "end": seg.get("end"), "text": seg.get("text", "")})
    analysis = report.get("analysis") or {}
    for key in ("silence", "black", "frozen"):
        if key in types:
            for r in analysis.get(key) or []:
                out.append({"type": key, "start": float(r.get("start", 0)),
                            "end": r.get("end"), "text": ""})
    out.sort(key=lambda m: m["start"])
    return out


# ---------------------------------------------------------------- formats
def to_xml(report: dict, markers: list[dict], fps: float) -> str:
    root = ET.Element("watch"); root.set("version", "1.0")
    src = ET.SubElement(root, "source")
    info = report.get("info") or {}
    src.set("path", xml_safe(str(report.get("source", ""))))
    src.set("title", xml_safe(str(info.get("title") or "")))
    src.set("duration_seconds", f"{float(report.get('duration') or 0):.2f}")
    src.set("transcript_source", str(report.get("transcript_source") or "none"))
    node = ET.SubElement(root, "markers"); node.set("count", str(len(markers)))
    for m in markers:
        el = ET.SubElement(node, "marker")
        el.set("type", m["type"])
        el.set("seconds", f"{m['start']:.2f}")
        el.set("timecode", tc_from_seconds(m["start"], fps))
        if m["end"] is not None:
            el.set("end_seconds", f"{float(m['end']):.2f}")
            el.set("duration", f"{float(m['end']) - m['start']:.2f}")
        el.text = xml_safe(_label(m["type"], m["text"]))
    raw = ET.tostring(root, encoding="utf-8")
    return minidom.parseString(raw).toprettyxml(indent="  ")


def to_resolve_edl(report: dict, markers: list[dict], fps: float,
                   start_tc: str = "01:00:00:00", title: str = "watch markers") -> str:
    base = frames_from_tc(start_tc, fps)
    fps_i = int(round(fps)) or 30
    # Assign each marker a unique frame so none collide on import (Resolve can't
    # place two markers on the same frame).
    positions = unique_frame_positions(markers, fps)
    lines = [f"TITLE: {title}", "FCM: NON-DROP FRAME", ""]
    for i, (m, pos) in enumerate(zip(markers, positions), start=1):
        dur_frames = 1
        if m["end"] is not None:
            dur_frames = max(1, int(round((float(m["end"]) - float(m["start"])) * fps_i)))
        rec_in = tc_from_frames(base + pos, fps)
        rec_out = tc_from_frames(base + pos + dur_frames, fps)
        color = RESOLVE_COLORS.get(m["type"], "ResolveColorBlue")
        name = _label(m["type"], m["text"]).replace("|", "/")
        lines.append(f"{i:03d}  001      V     C        {rec_in} {rec_out} {rec_in} {rec_out}")
        lines.append(f" |C:{color} |M:{name} |D:{dur_frames}")
    return "\n".join(lines) + "\n"


def to_premiere_csv(report: dict, markers: list[dict], fps: float) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Marker Name", "Description", "In", "Out", "Duration", "Marker Type"])
    for m in markers:
        tin = tc_from_seconds(m["start"], fps)
        if m["end"] is not None:
            tout = tc_from_seconds(float(m["end"]), fps)
            dur = tc_from_seconds(float(m["end"]) - m["start"], fps)
        else:
            tout, dur = tin, "00:00:00:00"
        w.writerow([_label(m["type"], m["text"]), m["type"], tin, tout, dur, "Comment"])
    return buf.getvalue()


def to_fcpxml(report: dict, markers: list[dict], fps: float) -> str:
    """Minimal FCPXML with markers on a gap clip. Experimental — verify import."""
    fps_i = int(round(fps)) or 30
    frame_dur = f"1/{fps_i}s"
    total = float(report.get("duration") or 0)
    total_frames = int(round(total * fps_i))
    seq_dur = f"{total_frames}/{fps_i}s"
    title = xml_safe((report.get("info") or {}).get("title") or "watch")

    def rt(sec):
        return f"{int(round(float(sec) * fps_i))}/{fps_i}s"

    marks = []
    for m in markers:
        dur = rt(float(m["end"]) - m["start"]) if m["end"] is not None else frame_dur
        val = xml_safe(_label(m["type"], m["text"])).replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
        marks.append(f'          <marker start="{rt(m["start"])}" duration="{dur}" value="{val}"/>')
    marks_xml = "\n".join(marks)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE fcpxml>
<fcpxml version="1.9">
  <resources>
    <format id="r1" name="FFVideoFormat" frameDuration="{frame_dur}"/>
  </resources>
  <library>
    <event name="watch export">
      <project name="{title} — watch markers">
        <sequence format="r1" duration="{seq_dur}" tcStart="0s" tcFormat="NDF">
          <spine>
            <gap name="markers" offset="0s" duration="{seq_dur}" start="0s">
{marks_xml}
            </gap>
          </spine>
        </sequence>
      </project>
    </event>
  </library>
</fcpxml>
"""


FORMATS = {
    "xml": ("xml", to_xml),
    "resolve-edl": ("edl", to_resolve_edl),
    "premiere-csv": ("csv", to_premiere_csv),
    "fcpxml": ("fcpxml", to_fcpxml),
}


def export(report: dict, *, fmt: str, types: list[str] | None = None,
           fps: float | None = None) -> str:
    if fmt not in FORMATS:
        raise SystemExit(f"unknown format {fmt!r}; choose from {', '.join(FORMATS)}")
    if fps is None:
        fps = 30.0
    if types is None:
        types = ALL_TYPES if fmt == "xml" else EDITOR_DEFAULT_TYPES
    markers = collect_markers(report, types)
    _, fn = FORMATS[fmt]
    return fn(report, markers, fps)


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: export.py <report.json> [--format xml|resolve-edl|premiere-csv|fcpxml] "
              "[--types scene,silence,speech,black,frozen] [--fps N] [-o OUT]", file=sys.stderr)
        return 2
    report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    fmt = "xml"
    types = None
    fps = None
    out = None
    a = sys.argv[2:]
    i = 0
    while i < len(a):
        if a[i] == "--format":
            fmt = a[i + 1]; i += 2
        elif a[i] == "--types":
            types = [t.strip() for t in a[i + 1].split(",") if t.strip()]; i += 2
        elif a[i] == "--fps":
            fps = float(a[i + 1]); i += 2
        elif a[i] in ("-o", "--out"):
            out = a[i + 1]; i += 2
        else:
            i += 1
    text = export(report, fmt=fmt, types=types, fps=fps)
    if out:
        Path(out).write_text(text, encoding="utf-8")
        print(f"wrote {out} ({fmt})")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
