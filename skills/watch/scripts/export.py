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
import shutil
import subprocess
import sys
import xml.dom.minidom as minidom
from pathlib import Path
from urllib.request import pathname2url
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape as _xesc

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
    true_fps = fps or 30.0
    timebase = int(round(true_fps))
    frames = base_frames + int(round(max(0.0, float(seconds or 0)) * true_fps))
    f = frames % timebase
    total_s = frames // timebase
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
    positions: list[int] = []
    last = -1
    true_fps = fps or 30.0
    for m in markers:
        pos = int(round(float(m["start"]) * true_fps))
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
    # Assign each marker a unique frame so none collide on import (Resolve can't
    # place two markers on the same frame).
    positions = unique_frame_positions(markers, fps)
    lines = [f"TITLE: {title}", "FCM: NON-DROP FRAME", ""]
    for i, (m, pos) in enumerate(zip(markers, positions), start=1):
        dur_frames = 1
        if m["end"] is not None:
            dur_frames = max(1, int(round((float(m["end"]) - float(m["start"])) * fps)))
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


def _probe_media(path: str) -> dict:
    """Minimal ffprobe read for building an FCP7 timeline that references the media."""
    info = {"width": 1920, "height": 1080, "fps": 0.0, "duration": 0.0,
            "has_audio": False, "audio_rate": "48000"}
    if shutil.which("ffprobe") is None:
        return info
    r = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                        "-show_format", "-show_streams", str(Path(path).resolve())],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return info
    data = json.loads(r.stdout or "{}")
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})
    rate = v.get("avg_frame_rate") or "0/0"
    try:
        num, _, den = rate.partition("/")
        fps = float(num) / float(den) if float(den) else 0.0
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "width": v.get("width") or 1920,
        "height": v.get("height") or 1080,
        "fps": fps,
        "duration": float(fmt.get("duration") or 0.0),
        "has_audio": a is not None,
        "audio_rate": (a or {}).get("sample_rate") or "48000",
    }


def to_fcp7_xml(report: dict, markers: list[dict], fps: float) -> str:
    """FCP7 xmeml (v5) timeline that references the source video and carries the
    markers — the format ButterCut uses for Resolve, imported as a real timeline
    (no offline clips). Needs a local source file to reference."""
    src = report.get("source")
    if not src or not Path(str(src)).exists():
        raise SystemExit("fcp7-xml export needs a local source video file to reference")
    m = _probe_media(str(src))
    vfps = m["fps"] or fps or 24.0
    timebase = int(round(vfps))
    ntsc = "TRUE" if abs(vfps - round(vfps)) > 0.01 else "FALSE"
    total = m["duration"] or float(report.get("duration") or 0.0)
    dur_f = max(1, int(round(total * vfps)))
    filename = Path(str(src)).name
    title = (report.get("info") or {}).get("title") or filename
    pathurl = "file://localhost" + pathname2url(str(Path(str(src)).resolve()))
    has_audio = m["has_audio"]
    positions = unique_frame_positions(markers, vfps)

    def e(s):
        return _xesc(str(s))

    rate_xml = f"<rate><timebase>{timebase}</timebase><ntsc>{ntsc}</ntsc></rate>"
    chars = (f"<samplecharacteristics>{rate_xml}<width>{m['width']}</width>"
             f"<height>{m['height']}</height><anamorphic>FALSE</anamorphic>"
             f"<pixelaspectratio>square</pixelaspectratio><fielddominance>none</fielddominance>"
             f"</samplecharacteristics>")
    L = ['<?xml version="1.0" encoding="UTF-8"?>', "<!DOCTYPE xmeml>", '<xmeml version="5">',
         '  <sequence id="sequence-1">',
         f"    <name>{e(title)} — watch markers</name>",
         f"    <duration>{dur_f}</duration>", f"    {rate_xml}",
         f"    <in>0</in><out>{dur_f}</out>",
         f"    <timecode>{rate_xml}<frame>0</frame><displayformat>NDF</displayformat></timecode>",
         "    <media>", "      <video>", f"        <format>{chars}</format>",
         "        <track>", '          <clipitem id="clipitem-1">',
         f"            <name>{e(filename)}</name><enabled>TRUE</enabled>",
         f"            <duration>{dur_f}</duration><start>0</start><end>{dur_f}</end>"
         f"<in>0</in><out>{dur_f}</out>",
         '            <file id="file-1">',
         f"              <name>{e(filename)}</name><pathurl>{e(pathurl)}</pathurl>",
         f"              {rate_xml}<duration>{dur_f}</duration>",
         f"              <timecode>{rate_xml}<frame>0</frame><displayformat>NDF</displayformat></timecode>",
         f"              <media><video>{chars}</video>"
         + (f"<audio><samplecharacteristics><samplerate>{m['audio_rate']}</samplerate>"
            f"<sampledepth>16</sampledepth></samplecharacteristics></audio>" if has_audio else "")
         + "</media>",
         "            </file>",
         "            <sourcetrack><mediatype>video</mediatype><trackindex>1</trackindex></sourcetrack>",
         "          </clipitem>", "        </track>", "      </video>"]
    if has_audio:
        L += ["      <audio>", "        <track>", '          <clipitem id="clipitem-2">',
              f"            <name>{e(filename)}</name><enabled>TRUE</enabled>",
              f"            <duration>{dur_f}</duration><start>0</start><end>{dur_f}</end>"
              f"<in>0</in><out>{dur_f}</out>",
              '            <file id="file-1"/>',
              "            <sourcetrack><mediatype>audio</mediatype><trackindex>1</trackindex></sourcetrack>",
              "          </clipitem>", "        </track>", "      </audio>"]
    L += ["    </media>"]
    for mk, pos in zip(markers, positions):
        if mk["end"] is not None:
            out = pos + max(1, int(round((float(mk["end"]) - float(mk["start"])) * vfps)))
        else:
            out = -1
        name = _label(mk["type"], mk["text"])
        L.append(f"    <marker><name>{e(name)}</name><comment>{e(mk['type'])}</comment>"
                 f"<in>{pos}</in><out>{out}</out></marker>")
    L += ["  </sequence>", "</xmeml>", ""]
    return "\n".join(L)


def removed_segments(duration: float, silences: list[dict], *,
                     pad: float = 0.2, min_removable: float = 0.3) -> list[tuple]:
    """Return merged dead-air spans after applying padding and minimum length."""
    cuts = []
    for s in sorted(silences or [], key=lambda x: float(x.get("start", 0))):
        a = max(0.0, float(s.get("start", 0)) + pad)
        b = min(duration, float(s.get("end", 0)) - pad)
        if b - a >= min_removable:
            cuts.append((a, b))
    merged = []
    for a, b in sorted(cuts):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def kept_segments(duration: float, silences: list[dict], *,
                  pad: float = 0.2, min_removable: float = 0.3) -> list[tuple]:
    """Return (start, end) spans to keep after removing padded dead air."""
    cuts = removed_segments(
        duration, silences, pad=pad, min_removable=min_removable)
    kept, prev = [], 0.0
    for a, b in cuts:
        if a > prev:
            kept.append((prev, a))
        prev = max(prev, b)
    if prev < duration:
        kept.append((prev, duration))
    return [(a, b) for a, b in kept if b - a > 0.05]


def to_fcp7_cut(report: dict, markers: list[dict], fps: float, *,
                pad: float = 0.2, min_removable: float = 0.3) -> str:
    """FCP7 xmeml timeline with the dead air CUT OUT — the kept segments laid
    back-to-back into a tightened edit (same idea as ButterCut). Needs a local
    source file and `--analyze` silence data in the report."""
    if "analysis" not in report:
        raise SystemExit(
            "fcp7-cut export requires signal analysis; run watch.py with --analyze "
            "or include an analysis key in the report")
    src = report.get("source")
    if not src or not Path(str(src)).exists():
        raise SystemExit("fcp7-cut export needs a local source video file")
    m = _probe_media(str(src))
    vfps = m["fps"] or fps or 24.0
    timebase = int(round(vfps))
    ntsc = "TRUE" if abs(vfps - round(vfps)) > 0.01 else "FALSE"
    total = m["duration"] or float(report.get("duration") or 0.0)
    src_dur_f = max(1, int(round(total * vfps)))
    filename = Path(str(src)).name
    title = (report.get("info") or {}).get("title") or filename
    pathurl = "file://localhost" + pathname2url(str(Path(str(src)).resolve()))
    has_audio = m["has_audio"]

    silences = (report.get("analysis") or {}).get("silence") or []
    segs = kept_segments(total, silences, pad=pad, min_removable=min_removable)
    if not segs:
        segs = [(0.0, total)]

    def e(s):
        return _xesc(str(s))

    rate_xml = f"<rate><timebase>{timebase}</timebase><ntsc>{ntsc}</ntsc></rate>"
    chars = (f"<samplecharacteristics>{rate_xml}<width>{m['width']}</width>"
             f"<height>{m['height']}</height><anamorphic>FALSE</anamorphic>"
             f"<pixelaspectratio>square</pixelaspectratio><fielddominance>none</fielddominance>"
             f"</samplecharacteristics>")
    audio_media = (f"<audio><samplecharacteristics><samplerate>{m['audio_rate']}</samplerate>"
                   f"<sampledepth>16</sampledepth></samplecharacteristics></audio>" if has_audio else "")
    file_inner = (f"<name>{e(filename)}</name><pathurl>{e(pathurl)}</pathurl>{rate_xml}"
                  f"<duration>{src_dur_f}</duration>"
                  f"<timecode>{rate_xml}<frame>0</frame><displayformat>NDF</displayformat></timecode>"
                  f"<media><video>{chars}</video>{audio_media}</media>")

    # Build clip payloads: each kept span becomes a clipitem laid back-to-back.
    payloads, tl = [], 0
    for i, (a, b) in enumerate(segs):
        dur_f = max(1, int(round((b - a) * vfps)))
        src_in = int(round(a * vfps))
        payloads.append({"n": i + 1, "src_in": src_in, "src_out": src_in + dur_f,
                         "tl_start": tl, "tl_end": tl + dur_f, "dur": dur_f})
        tl += dur_f
    seq_dur = tl or src_dur_f

    def _links(p):
        video = (f'<link><linkclipref>clipitem-video-{p["n"]}</linkclipref>'
                 f'<mediatype>video</mediatype><trackindex>1</trackindex>'
                 f'<clipindex>{p["n"]}</clipindex></link>')
        if not has_audio:
            return video
        return (video
                + f'<link><linkclipref>clipitem-audio-{p["n"]}</linkclipref>'
                  f'<mediatype>audio</mediatype><trackindex>1</trackindex>'
                  f'<clipindex>{p["n"]}</clipindex><groupindex>1</groupindex></link>')

    def _clipitem(kind, p):
        cid = f'clipitem-{kind}-{p["n"]}'
        st = "video" if kind == "video" else "audio"
        return (f'<clipitem id="{cid}"><name>{e(filename)}</name><enabled>TRUE</enabled>'
                f'<duration>{p["dur"]}</duration><start>{p["tl_start"]}</start><end>{p["tl_end"]}</end>'
                f'<in>{p["src_in"]}</in><out>{p["src_out"]}</out>'
                f'<file id="file-1">{file_inner}</file>'
                f'<sourcetrack><mediatype>{st}</mediatype><trackindex>1</trackindex></sourcetrack>'
                f'{_links(p)}</clipitem>')

    L = ['<?xml version="1.0" encoding="UTF-8"?>', "<!DOCTYPE xmeml>", '<xmeml version="5">',
         '<sequence id="sequence-1">',
         f"<name>{e(title)} — watch cut</name><duration>{seq_dur}</duration>{rate_xml}",
         f"<in>0</in><out>{seq_dur}</out>",
         f"<timecode>{rate_xml}<frame>0</frame><displayformat>NDF</displayformat></timecode>",
         "<media>", f"<video><format>{chars}</format><track>"]
    L += [_clipitem("video", p) for p in payloads]
    L += ["</track></video>"]
    if has_audio:
        L += ["<audio><numOutputChannels>2</numOutputChannels>"
              f"<format><samplecharacteristics><samplerate>{m['audio_rate']}</samplerate>"
              "<sampledepth>16</sampledepth></samplecharacteristics></format><track>"]
        L += [_clipitem("audio", p) for p in payloads]
        L += ["</track></audio>"]
    L += ["</media>", "</sequence>", "</xmeml>", ""]
    return "\n".join(L)


FORMATS = {
    "xml": ("markers.xml", to_xml),
    "resolve-edl": ("markers.edl", to_resolve_edl),
    "premiere-csv": ("markers.csv", to_premiere_csv),
    "fcpxml": ("markers.fcpxml", to_fcpxml),
    "fcp7-xml": ("markers.xml", to_fcp7_xml),
    "fcp7-cut": ("cut.xml", to_fcp7_cut),
}


def export(report: dict, *, fmt: str, types: list[str] | None = None,
           fps: float | None = None, cut_pad: float = 0.2,
           cut_min: float = 0.3) -> str:
    if fmt not in FORMATS:
        raise SystemExit(f"unknown format {fmt!r}; choose from {', '.join(FORMATS)}")
    if fps is None:
        fps = 30.0
    if types is None:
        types = ALL_TYPES if fmt == "xml" else EDITOR_DEFAULT_TYPES
    markers = collect_markers(report, types)
    _, fn = FORMATS[fmt]
    if fmt == "fcp7-cut":
        return fn(report, markers, fps, pad=cut_pad, min_removable=cut_min)
    return fn(report, markers, fps)


def cut_preview(report: dict, *, pad: float = 0.2,
                min_removable: float = 0.3) -> str:
    """Human-readable summary of the spans removed by an fcp7-cut export."""
    total = float(report.get("duration") or 0.0)
    cuts = removed_segments(
        total, (report.get("analysis") or {}).get("silence") or [],
        pad=pad, min_removable=min_removable)
    removed = sum(b - a for a, b in cuts)
    tightened = max(0.0, total - removed)
    percent = (removed / total * 100.0) if total else 0.0

    def stamp(seconds: float) -> str:
        minutes, sec = divmod(max(0.0, seconds), 60)
        return f"{int(minutes)}:{sec:04.1f}"

    lines = [f"{len(cuts)} cuts removed, {stamp(total)} → {stamp(tightened)} "
             f"({percent:.1f}% removed)"]
    lines += [f"cut {i}: {stamp(a)}–{stamp(b)} ({b - a:.1f}s)"
              for i, (a, b) in enumerate(cuts, start=1)]
    return "\n".join(lines)


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: export.py <report.json> "
              "[--format xml|resolve-edl|premiere-csv|fcpxml|fcp7-xml|fcp7-cut] "
              "[--types scene,silence,speech,black,frozen] [--fps N] [-o OUT]",
              file=sys.stderr)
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
