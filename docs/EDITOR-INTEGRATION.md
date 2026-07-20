# Editor integration — getting markers onto your timeline

`watch` can export its markers (scene changes, dead-air, transcript segments, and
optionally black/frozen regions) into formats your NLE understands. **DaVinci
Resolve is the primary, first-class target.** Premiere and Final Cut are
supported too — their protocols are documented below.

## Generate a marker file

Two ways:

```bash
# one-shot, straight from a watch run:
python3 watch.py "my-cut.mov" --export fcp7-cut
#   → writes my-cut.cut.xml next to the source

# or from an existing report.json:
python3 export.py report.json --format resolve-edl -o markers.edl
```

`--format` (or `--export`): `fcp7-cut` | `fcp7-xml` | `resolve-edl` |
`premiere-csv` | `fcpxml` | `xml`
`--types` (or `--export-types`): default `scene,silence,speech`. Add `black,frozen`
for render-QA on talking-head / screen content (they're noisy on cinematic b-roll,
where holding a shot is intentional).

Every marker carries an `HH:MM:SS:FF` timecode. Pass `--fps` to match your
timeline's frame rate (the one-shot form uses the source video's fps automatically).
One-shot local exports use namespaced filenames: `clip.cut.xml`,
`clip.markers.xml`, `clip.markers.edl`, `clip.markers.csv`, or
`clip.markers.fcpxml`. Existing files are preserved and the new export receives
an incrementing suffix such as `clip.markers-2.xml`.

---

## DaVinci Resolve — single-source exports (`fcp7-cut` / `fcp7-xml`)

Use **`--export fcp7-cut`** for a tightened timeline with detected dead air
removed. Signal analysis is enabled automatically; tune it with `--silence-db`,
`--min-silence`, `--cut-pad`, and `--cut-min`. Use **`--export fcp7-xml`** for
the full uncut clip with markers. Both are FCP7 xmeml (v5) timelines that
reference your video.

**Import:**
1. **File ▸ Import ▸ Timeline…** and pick the `.xml` (it sits next to your video,
   namespaced as `clip.cut.xml` or `clip.markers.xml`).
2. Resolve should build a **new timeline with your clip and markers**. If it
   asks to relink, point it at the source file in the same folder.
3. Confirm the clip is online and the markers landed correctly before calling
   the export Resolve-ready. XML parsing alone proves structure, not application
   compatibility with the installed Resolve version.

Markers import named and positioned (e.g. "Dead air", "Scene", the speech text)
with correct durations. **Tradeoff: FCP7 xmeml markers do not carry color** — they
all import one color. For **color-coded** markers (red dead-air, green speech,
blue scene) use the scripting-API path below.

### Combined multi-source timelines

Combined selects/stringouts are a different handoff from the single-source
exports above. In Resolve 21.0 public beta, a structurally valid FCP7 XML with
43 unique sources and 57 selections failed media discovery for all 43 sources.
Even after exact filenames and clean paths were supplied, import-based timeline
creation could collapse repeated source uses from 57 selections to 43.

For combined timelines—especially mixed-camera or mixed-frame-rate work that
reuses clips—use the scripting-API builder:

```bash
python3 skills/watch/scripts/resolve_multisource_timeline.py selects.csv \
  --media-root "/path/to/flat-media-or-symlink-folder" \
  --timeline-name "Online Master" \
  --expected-audio-count 57
```

The CSV requires `source_file`, `source_in`, and `source_out`. Optional
`sequence_in`, `voiceover_purpose`, and `voiceover_draft` columns create
voiceover markers. Each required filename must exist directly under one of the
`--media-root` folders; symlinks are supported, so originals do not need to be
copied or changed.

The builder deliberately:

1. validates the CSV and every source path;
2. preloads unique sources into the Media Pool;
3. appends every selection one at a time instead of as a batch;
4. checks video, optional audio, marker, and media-link counts; and
5. saves the Resolve project only after those checks pass.

The April 9 mixed-camera incident, chronology correction, and full handoff are
recorded in
[`SESSION-HANDOFF-2026-07-18-APRIL-9.md`](SESSION-HANDOFF-2026-07-18-APRIL-9.md).

If XML is also delivered, keep `<clipitem><name>` and `<file><name>` identical
to the exact on-disk filename. Put human-readable editorial labels in the CSV,
markers, or notes—not in fields Resolve may use for media matching.

**Acceptance language:**

- Before a live import: “structurally valid FCP7 XML; Resolve import unverified.”
- After a live check: record Resolve version, project and timeline names,
  unique-source count, video/audio edit counts, marker count, online/link state,
  and saved state.
- Never infer “no offline clips” from XML parsing or file existence alone.

### Colored markers via the scripting API (`resolve_markers.py`)

Adds markers straight to your **current** timeline with full color — no import
dialog at all. One-time setup: **Preferences ▸ System ▸ General ▸ "External
scripting using" = Local**. Then open your timeline and run:

```bash
python3 skills/watch/scripts/resolve_markers.py <report.json> --types scene,silence,speech
```

### EDL (`resolve-edl`) — legacy, not recommended

Resolve's *Import Timeline Markers from EDL* is version-sensitive and easy to
misfire (importing an EDL as a *timeline* instead builds offline clips). Prefer
`fcp7-xml`. If you must: right-click the timeline in the Media Pool ▸ *Timelines
▸ Import ▸ Timeline Markers from EDL* — NOT File ▸ Import ▸ Timeline.

---

## Adobe Premiere Pro  (`premiere-csv`)

Premiere imports a marker CSV with columns
`Marker Name, Description, In, Out, Duration, Marker Type`.

**Import:**
1. Open the sequence.
2. In the **Markers** panel menu (or **File ▸ Import** in recent versions),
   choose **Import Markers from CSV…** and select `markers.csv`.
3. In/Out timecodes are timeline-relative (`00:00:00:00` start). If your sequence
   starts elsewhere, offset accordingly.

Premiere also reads **FCP7 XML**; if a future `--format premiere-xml` is added it
will target that. For now CSV is the supported path.

---

## Final Cut Pro  (`fcpxml` — experimental)

`--format fcpxml` writes an FCPXML (v1.9) with the markers on a gap clip.

**Import:** **File ▸ Import ▸ XML…** and select `markers.fcpxml`.

> **Status: experimental.** FCPXML is strict and version-sensitive; markers must
> live on clips/gaps with exact rational-time framing. This export parses as valid
> XML and follows the schema, but confirm it lands correctly in your FCP version
> before relying on it. File an issue with your FCP version if it doesn't.

---

## The generic XML (`xml`)

`--format xml` (the default) is a clean, indented markers XML that isn't tied to
any editor — one `<marker>` per event with `seconds`, `timecode`, `type`, optional
`duration`, and a text label. Use it to build your own transform, feed another
tool, or diff two cuts. It's the easiest thing to parse.

---

## Marker types at a glance

| type | source | typical use |
|------|--------|-------------|
| `scene` | scene-change / keyframe detection | chapter points, shot list |
| `speech` | transcript segment (with text) | subtitle/chapter reference, navigation |
| `silence` | `--analyze` silencedetect | dead-air cut candidates |
| `black` | `--analyze` blackdetect | dropped/black-frame QA (talking-head/screen) |
| `frozen` | `--analyze` freezedetect | frozen-video QA (talking-head/screen) |
