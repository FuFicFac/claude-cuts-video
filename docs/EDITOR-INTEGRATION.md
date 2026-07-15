# Editor integration — getting markers onto your timeline

`watch` can export its markers (scene changes, dead-air, transcript segments, and
optionally black/frozen regions) into formats your NLE understands. **DaVinci
Resolve is the primary, first-class target.** Premiere and Final Cut are
supported too — their protocols are documented below.

## Generate a marker file

Two ways:

```bash
# one-shot, straight from a watch run:
python3 watch.py "my-cut.mov" --analyze --export resolve-edl
#   → writes markers.edl into the work dir

# or from an existing report.json:
python3 export.py report.json --format resolve-edl -o markers.edl
```

`--format` (or `--export`): `resolve-edl` | `premiere-csv` | `fcpxml` | `xml`
`--types` (or `--export-types`): default `scene,silence,speech`. Add `black,frozen`
for render-QA on talking-head / screen content (they're noisy on cinematic b-roll,
where holding a shot is intentional).

Every marker carries an `HH:MM:SS:FF` timecode. Pass `--fps` to match your
timeline's frame rate (the one-shot form uses the source video's fps automatically).

---

## DaVinci Resolve  (primary — `resolve-edl`)

The EDL uses Resolve's marker comment convention (`|C:` color, `|M:` name,
`|D:` duration-in-frames), colored by type: scene = blue, dead air = red,
speech = green, black = yellow, frozen = cyan.

**Import:**
1. Open your timeline in the **Edit** page.
2. Make sure the timeline start timecode matches the EDL's (`01:00:00:00` by
   default — Resolve's standard). If your timeline starts at `00:00:00:00`,
   regenerate with `--start-tc 00:00:00:00` (via `export.py`) or set the timeline
   start to `01:00:00:00`.
3. **File ▸ Import ▸ Timeline Markers from EDL…** (or right-click the timeline in
   the Media Pool ▸ *Import ▸ Timeline Markers from EDL*), pick `markers.edl`.
4. Markers land at their record timecodes, colored and named.

Resolve also imports **FCPXML** (`--format fcpxml`) as a full timeline with
markers if you prefer that route.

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
