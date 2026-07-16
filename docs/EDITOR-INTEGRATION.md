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

## DaVinci Resolve  (recommended — `fcp7-cut` / `fcp7-xml`) ✅ verified

Use **`--export fcp7-cut`** for a tightened timeline with detected dead air
removed. Signal analysis is enabled automatically; tune it with `--silence-db`,
`--min-silence`, `--cut-pad`, and `--cut-min`. Use **`--export fcp7-xml`** for
the full uncut clip with markers. Both are FCP7 xmeml (v5) timelines that
reference your video.

**Import:**
1. **File ▸ Import ▸ Timeline…** and pick the `.xml` (it sits next to your video,
   namespaced as `clip.cut.xml` or `clip.markers.xml`).
2. Resolve builds a **new timeline with your clip on it and the markers already
   placed** — no offline clips. If it asks to relink, point it at the `.mp4` in
   the same folder.

Markers import named and positioned (e.g. "Dead air", "Scene", the speech text)
with correct durations. **Tradeoff: FCP7 xmeml markers do not carry color** — they
all import one color. For **color-coded** markers (red dead-air, green speech,
blue scene) use the scripting-API path below.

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
