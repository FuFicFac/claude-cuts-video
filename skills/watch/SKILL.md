---
name: watch
description: Watch a video (local file or URL). Extracts frames + a transcript (local Whisper first, private by default) so the agent can answer questions about what's on screen and what's said. Includes production/QA modes for reviewing your own renders.
argument-hint: "<video-url-or-path> [question]"
allowed-tools: Bash, Read, AskUserQuestion
license: MIT
user-invocable: true
---

# /watch — Claude Cuts Video

You don't have a native video input; this skill gives you one. A set of Python scripts get captions or transcribe locally, extract frames as JPEGs, and print frame paths + a timestamped transcript. You then **Read each frame path** to see the images and combine them with the transcript to answer the user.

Local-first and private: transcription runs on the user's machine by default. Nothing is uploaded unless the user explicitly opts into cloud transcription.

## Resolve `SKILL_DIR` (do this before any command)

Set `SKILL_DIR` to the **absolute path of the directory containing THIS SKILL.md** (your harness reported it when you Read this file). The scripts are always a sibling: `SKILL_DIR/scripts/watch.py`. Guard once:

```bash
SKILL_DIR="<absolute directory of this SKILL.md>"
[ -f "$SKILL_DIR/scripts/watch.py" ] || { echo "scripts/watch.py not found under $SKILL_DIR" >&2; exit 1; }
```

This is host-agnostic (Claude Code, Codex, Cursor, Gemini CLI) — it does not rely on any harness-specific environment variable.

## Step 0 — Preflight (no auto-install)

```bash
python3 "$SKILL_DIR/scripts/doctor.py"
```

Branch on the **capability** result, not a single ready/not-ready:

- **Exit 2** (`can_watch_local` false → ffmpeg/ffprobe missing): show the printed install commands and stop. Nothing works without these.
- **Exit 3** (degraded): still proceed. A **local file** does not need yt-dlp — proceed even if `can_watch_urls` is false. If transcription is unavailable, tell the user it'll be frames-only and how to enable it.
- **Exit 0**: proceed.

**Model-download consent:** if the user wants a transcript but no Whisper model is cached, doctor's gap will say so. **Do not download a model silently, and do not run the fetch command yourself** — tell the user the one-time command to cache a model (~40–150 MB) and let them run it, or proceed frames-only. This "no auto-install" rule applies to models too. **Never run an installer — package or model — for the user.**

## When to use

- User pastes a video URL (YouTube, Vimeo, X, TikTok, most yt-dlp sites) and asks about it.
- User points at a local file (`.mp4`, `.mov`, `.mkv`, `.webm`, …).
- User types `/watch <url-or-path> [question]`.

## Public YouTube acquisition

Use the normal yt-dlp path first. If a public YouTube request produces no
usable media or metadata because of a reload/SABR/player-client failure,
`acquire.py` automatically retries once with yt-dlp's public Android client and
a conservative format. Do not add cookies, browser sessions, login data, or PO
tokens for this fallback. If both attempts fail, report the yt-dlp error and
stop instead of weakening the privacy boundary.

## How to invoke

Separate the source from any question, then:

```bash
python3 "$SKILL_DIR/scripts/watch.py" "<source>" [flags]
```

Flags:
- `--detail transcript|efficient|balanced|thorough` — fidelity dial. transcript = no frames (skips video download when captions exist); efficient = fast keyframes (cap 50); balanced = scene-aware (cap 100, default); thorough = scene-aware, uncapped.
- `--start T` / `--end T` — focus on a section (`SS`, `MM:SS`, `HH:MM:SS`). Denser sampling; transcript auto-filters.
- `--timestamps T1,T2,…` — grab a frame at each absolute time (transcript-cue frames; see below).
- `--max-frames N` — override the detail cap.
- `--resolution W` — frame width px (default 512; bump to 1024 only to read on-screen text).
- `--fps F` — override auto-fps (clamped to 2.0 unless `--allow-fast`).
- `--allow-fast` — raise the fps ceiling to 8.0 for fast action.
- `--transcribe auto|local|cloud|off` — default `auto` = captions → local Whisper → cloud (only if a key exists). **`local` = never touches the cloud even if a key is set (privacy).** `cloud` = force cloud. `off` = no transcript.
- `--whisper-model NAME` — local model; defaults to the best already-cached model. Never triggers a download.
- `--cloud groq|openai` — which cloud backend if cloud is used.
- `--analyze` — run measured signal analysis (black/frozen/silence) and add a `## Signal analysis` section.
- `--silence-db N` / `--min-silence SEC` — silence detector threshold and minimum duration (defaults: `-30`, `0.5`).
- `--cut-pad SEC` / `--cut-min SEC` — preserve padding around speech and require a minimum removable span in `fcp7-cut` (defaults: `0.2`, `0.3`).
- `--export fcp7-cut|fcp7-xml|resolve-edl|premiere-csv|fcpxml|xml` — write an editor file next to a local source. `fcp7-cut` is a tightened timeline with detected dead air removed and automatically enables analysis; `fcp7-xml` is the full clip with markers. Outputs are namespaced (`clip.cut.xml`, `clip.markers.xml`, `clip.markers.edl`, and so on), and existing files are never overwritten. URL exports go to the work dir.
- `--export-types scene,silence,speech[,black,frozen]` — which marker types to export (default `scene,silence,speech`).
- `--no-dedup` — keep near-duplicate frames.
- `--out-dir DIR` — override the working dir. By default the work dir is **stable per source** (derived from the file identity), so a rerun on the same video lands in the same dir.
- `--out PATH` — also write the Markdown report to `PATH` (a crash-safe copy outside the work dir).
- `--json` — retained for back-compat; the `report.json` sidecar is now always written.

## Crash-safe & resumable

Transcribing a long video is a slow local GPU job. The engine is built so an interrupted run never has to repeat it:

- **Stable work dir.** With no `--out-dir`, the work dir name is derived from the source file's identity (path + size + mtime), so the *same command* re-run on the *same video* reuses the prior run's work dir. (Reported on stderr as "reusing prior run's work dir".)
- **Checkpoint/resume.** whisper.cpp writes `whisper_out.json` only after it finishes. On a rerun, if a completed `whisper_out.json` (and the extracted `audio.mp3`) already exist in the work dir, they are reused and transcription is skipped entirely — a 40-minute job is never repeated because a wrapper died.
- **Report always persisted.** `report.md` and `report.json` are written into the work dir **before** the report is printed to stdout, so a wrapper/harness that dies right after transcription still leaves a recoverable report on disk (not just an orphaned `whisper_out.json`).

**To recover an interrupted run, just run the exact same command again.** It will reuse the finished transcription and complete in seconds, leaving `report.md` in the work dir. If whisper finished but you only have `whisper_out.json`, rerunning the same command reassembles the report from it.

## Where the deliverables go (HARD RULE — do not improvise)

Any job that produces an edit from a **local** source has exactly two output
locations, both **inside the footage's own folder**. Never a sibling folder next
to the footage folder, never left in a temp/scratch dir.

**1. The importable timeline goes in the footage folder root, beside the clips.**

```text
<Footage Folder>/
  my-clip.mp4              ← the original, never moved or renamed
  my-clip.cut.xml          ← the deliverable, RIGHT HERE next to the media
  selects.csv              ← multi-source jobs only
```

The XML/EDL the editor actually opens must be co-located with the media it
references. When it is separated from the clips, Resolve imports every item
**offline**, forces a manual relink, and then crashes during the relink. This is
not theoretical — it happened twice on a real cut. Co-location lets it link on
import with no relink step.

**2. Everything else goes in ONE subfolder inside that same folder.**

```text
<Footage Folder>/
  my-clip.mp4
  my-clip.cut.xml
  my-clip Cut Notes/       ← or "<Project> Edit/" for a multi-source project
    README.md              ← what this cut is, params used, how to reuse it
    report.md              ← the watch report
    CUT-NOTES.md           ← the removed-span list / paper edit / selects
    analysis/              ← work dir: frames, transcript, report.json, whisper_out.json
```

Point `--out-dir` at that subfolder up front so nothing is ever stranded in
scratch. `--export` always writes beside the source regardless of `--out-dir`, so
the two locations fall out correctly on their own.

**`analysis/` is a preserved artifact, not garbage.** The frames and transcript
are the expensive part of the job. Keeping them lets another agent re-cut the
same footage without re-watching or re-transcribing it. Deleting the breakdown or
abandoning it in temp is a defect — the "Clean up" section below applies only to
throwaway Q&A passes, never to a delivered edit.

## Deliverable default — XML, never a render (HARD RULE)

When the task is to **build an edit** from footage, the deliverable is the
**editable XML timeline** (FCP7 xmeml referencing the ORIGINAL files, with exact
on-disk filenames as media identity) plus the notes folder. **Hand that over and
stop.** Do not render an MP4, a mezzanine, or a "rough cut" file. The user
fine-cuts from the originals; a baked render is wasted time, wasted disk, and the
wrong resolution.

Render a video file **only** when the user explicitly asks for one in that same
request. Never render "to be helpful," never to show the cut — the XML *is* the
cut. Validate with `xmllint --noout` and label the result "structurally valid
FCP7 XML; NLE import unverified" unless a live import was actually checked.

## Delegation (multi-agent hosts)

On hosts that support subagents (Claude Code `Agent` tool or similar), split the work by what it actually needs — judgment vs. mechanics:

- **Mechanics → cheapest agent (e.g. Haiku).** Dispatch to a subagent: running `doctor.py`, `watch.py` (download, frame extraction, transcription), export commands (`--export …`), focused re-runs (`--timestamps`, `--resolution 1024`), and Resolve scripts. Give it the exact commands; it runs them and reports back paths/output. Zero editorial latitude.
- **Judgment → the director model (the one the user is talking to).** The director reads the **raw transcript** and **every frame** itself and makes every editorial call — cut lists, QA verdicts, pacing, continuity. Do not delegate judgment, and do not interpose a summarizing relay between the director and the transcript: paraphrase destroys the exact wording and timestamps cut decisions depend on.
- **Do not gate frame-reading on the transcript when acting as editor.** Transcript-first triage is fine for cheap Q&A ("what's this video about"), but for any production/QA/editing mode the frames are the editing surface — the director views the full frame set at the chosen detail level. The expensive part is the product; spend there, save on mechanics.
- The economics: frames dominate token cost and must be seen by whoever judges. The win from delegation is keeping the director's context clean of command output and pipeline noise — reserved for what appears on screen.

On single-agent hosts, ignore this section and do everything inline as described below.

## Building an edit? Read the editorial doctrine first

When the task is **assembling an edit** from the user's footage — a documentary, travel piece, recap, montage, or any multi-clip cut (not just watching/QA-ing one video) — read `references/editorial-doctrine.md` (sibling of this file: `SKILL_DIR/references/editorial-doctrine.md`) **before designing the cut**. It defines: lifted narration (the user's own in-field voice over B-roll — hunt for it first), sibling audio files as timeline media with real handles, the documentary grammar catalog (J/L cuts, nat swells, cutaways, callbacks, readable-text breakouts) and its content-type scoping, the editable-delivery contract (original media + split audio tracks + individual alpha graphics — never a flattened premix), and the self-contained Resolve Package handoff format. The delivery contract is not optional: an edit delivered as a flat render or against re-encoded intermediates is an unfinished job.

## Editor markers (DaVinci Resolve first-class)

Turn a watched video into timeline markers for an editor. Scene changes, dead-air
(from `--analyze`), and transcript segments become colored, timecoded markers.

```bash
python3 "$SKILL_DIR/scripts/watch.py" "my-cut.mov" --analyze --export fcp7-xml
```

**For a single watched source**, use `--export fcp7-cut` for a tightened edit or
`--export fcp7-xml` for the full clip with markers. They write FCP7 xmeml
timelines next to the video (`my-cut.cut.xml` / `my-cut.markers.xml`). Treat XML
parsing as structural validation only: do not promise “Resolve-ready” or “no
offline clips” until the timeline has been imported and checked in the user's
actual Resolve version.

**FCP7-XML silent-audio trap (mp4/AAC sources, confirmed 2026-08-25).** xmeml
cannot describe the source's channel layout, so Resolve can import a `.cut.xml`
with every audio clipitem present, linked, and enabled — but mapped
`{"channel_idx":[1],"type":"mono"}`, which on an AAC stereo source plays
SILENT with no waveform. The same spans appended through the scripting API map
stereo `[1,2]` and play correctly. Consequences: when Resolve is open, build
the timeline via the API even for a single source (`resolve_build_cut.py`-style
cutplan; the XML stays beside the media as the archive/portable fallback), and
when a user reports "clips imported but no sound," check
`TimelineItem.GetSourceAudioChannelMapping()` before anything else — this
mapping is the usual culprit, not offline media.

**Deeper failure — Resolve refuses the AAC entirely (confirmed 2026-08-25b).**
If even the RAW CLIP is silent in the source viewer and an audio-only render of
any timeline measures −91 dB (use `volumedetect`), the channel mapping is a red
herring: Resolve's decoder is returning zeroes for that AAC stream while
ffmpeg/Finder decode it fine (seen on a StreamYard/OBS livestream recording,
vanilla AAC-LC on paper; a fresh copy re-imported under a new name stays
silent, so it is not a stale cache). Fix: remux with untouched video and PCM
audio — `ffmpeg -i in.mp4 -map 0:v:0 -map 0:a:0 -c:v copy -c:a pcm_s16le
out.mov` (seconds of work) — verify with an audio-only render measured by
volumedetect, then cut against the PCM file as the edit master and keep the
original mp4 as the archive. The render-and-measure loop is the diagnostic:
never conclude "audio works" from item counts or channel mappings alone.

**For a combined multi-source timeline, especially one that reuses source
files, do not rely on one-step FCP7 XML import.** Building the timeline live
through Resolve's scripting API is the reliable path and should be the default
whenever Resolve is open with a project — it preloads media and appends clips
directly, sidestepping the fragile import entirely. Validate the selects CSV
headlessly first with `--preflight-only` (no Resolve needed).

**Page sensitivity (confirmed 2026-08-25):** the API connects from any Resolve
page, but timeline-level calls (`GetItemListInTrack`, markers, appends) are
flaky on the **Cut page** — they can return stale or empty results. Edit,
Media, and Color are reliable. Every script should call
`resolve.OpenPage("edit")` immediately after connecting so the user's current
page never matters; do not ask the user to switch pages manually. Set:

```bash
export RESOLVE_SCRIPT_API="/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting"
export RESOLVE_SCRIPT_LIB="/Applications/DaVinci Resolve/DaVinci Resolve.app/Contents/Libraries/Fusion/fusionscript.so"
export PYTHONPATH="$RESOLVE_SCRIPT_API/Modules/:$PYTHONPATH"
```

Media import off an external footage drive is slow — run the builder in the
background, never on a short foreground timeout. Still drop the importable XML in
the footage folder alongside the media as a fallback. Use
`resolve_multisource_timeline.py`: give it a selects CSV, a flat media folder (or
symlink bridge), and the target timeline name. The script preloads every unique
source, appends every select individually so Resolve cannot collapse repeated
uses, verifies edit/marker/link counts, and saves the project. Keep
`clipitem/name` and `file/name` equal to the exact on-disk filename in any XML;
put editorial labels in the CSV or markers, never in media identity fields.

```bash
python3 "$SKILL_DIR/scripts/resolve_multisource_timeline.py" selects.csv \
  --media-root "/path/to/flat-media-or-symlink-folder" \
  --timeline-name "Online Master" \
  --expected-audio-count 57
```

The required live acceptance test is: expected unique sources in the Media
Pool; expected video edits; expected audio edits when specified; every timeline
item linked to a Media Pool item; expected marker count; a visible online frame;
and a confirmed project save. If the live check was not performed, label the
artifact **“structurally valid FCP7 XML; Resolve import unverified.”**

FCP7 markers are one color; for color-coded markers on an existing timeline use
`resolve_markers.py`. Premiere (`premiere-csv`) and the legacy `resolve-edl` /
`fcpxml` are also available — full per-editor steps in
`docs/EDITOR-INTEGRATION.md`. For render-QA add `--export-types
scene,silence,speech,black,frozen` to also mark dropped/frozen frames.

## Travel editorial styles

For travel-footage editing, read `TRAVEL-EDITORIAL-PLAYBOOK.md` (repo `docs/`, or `docs/` beside this SKILL.md in a flat skill install) — four named styles (Verite Wander, Essay Route, Visual Poem, Kinetic Vlog), each with `--analyze` parameter presets, ASL targets, director judgment rules, a log to radio-cut to assembly pipeline mapped to this tool, and the house marker taxonomy.

## Read the frames, then answer

**Read every frame path the report lists, in ONE message (parallel Read calls)**, so you see them together. Frames are chronological with a `t=MM:SS` timestamp; align them to the transcript. Then answer the user's question directly, citing timestamps. If they asked nothing, summarize structure, key moments, visuals, and spoken content. Do not paste the raw transcript into chat unless asked.

## Focusing on a section

Use `--start/--end` for a named moment ("around 2:30", "the intro") or any video over ~10 minutes where the question is about one part — a focused pass beats a sparse full scan.

## Transcript-cue frames

Scene/keyframe selection can miss moments a presenter *flags* verbally ("look here", "notice this") because pointing at a slide is a low visual change. Read the transcript, pick those moments (your judgment, not a regex), then re-run with `--timestamps 4:32,7:10` pointed at the already-downloaded local file.

## Camera originals, BRAW, and proxies

Use a generated `.mov` or other standard proxy for visual analysis when the
camera original cannot be decoded reliably. Use the original file or its
companion WAV for audio only when the local tools can read it. Preserve the
camera-original filename as the media identity in manifests, selects, XML, and
Resolve imports; record the proxy path separately and map the proxy-derived
report back to that original. Never rename or move originals to make analysis
convenient.

State the boundary precisely: if frames came from a proxy, say **“visual
analysis from proxy mapped to the BRAW original,”** not “BRAW decoded” or “raw
analyzed.” Confirm proxy-to-original mapping before editing or relinking.

## Multi-camera date and chronology audits

Treat filesystem dates, camera dates, and inferred clock offsets as hypotheses,
not trip dates. Group adjacent clips into camera batches, inspect midpoint
frames across the full candidate batch (plus detailed frames from representative
start/middle/end clips), and compare visible places, daylight, wardrobe, spoken
clues, and known itinerary facts. Record the evidence and confidence for every
date assignment.

Do not merge camera batches into a day merely because a calculated offset
matches. Require independent visual, audio, or itinerary corroboration.
Preserve rejected or superseded mappings with an explicit status and reason;
do not silently overwrite them. If the evidence only excludes a day, report
that exclusion without inventing a replacement date.

## Production / QA modes (the differentiator)

**Honesty rule:** only *assert* what the tool actually measures. Frames + transcript can't prove caption-sync, dropped frames, dead air, or flicker — the `--analyze` detectors can prove some of it. Each mode is labelled **[measured]** (ffmpeg detectors) or **[heuristic review]** (your judgment from frames/transcript). Never dress a heuristic up as a measurement.

- **render-qa** — `--analyze` + `balanced`. **[measured]** black/dropped frames, frozen video, dead air. **[heuristic review]** text legibility, does it match the intended spec, on-screen color — call these eyeball checks; caption-sync would need OCR/alignment we don't do. Re-run focus-mode at `--resolution 1024` on suspect regions.
- **hook-analysis** — **[heuristic review]** first 3–10s (`--start 0 --end 10 --allow-fast`): does it stop the scroll? First frame, motion, on-screen text, spoken hook.
- **pacing-review** — scene-change density from the extraction timestamps **[measured-ish]** + **[heuristic]** flag long static stretches / rapid-cut fatigue.
- **continuity-check** — **[heuristic review]** multi-shot / AI sequences: does the set/subject stay consistent shot-to-shot? Use `--timestamps` at each shot boundary. Agent judgment, not a metric.
- **talking-head-cleanup** — **[measured]** dead-air via `--analyze` → cut candidates as `MM:SS–MM:SS`; **[heuristic]** filler / restarts from the transcript. Full procedure in **Talking-head protocol** below — do not run it from this bullet alone.
- **screen-recording-diagnosis** — **[heuristic review]** `efficient` keyframes; identify each UI state / step. Good for tutorials and bug repros.
- **ai-shot-eval** — **[heuristic review]** generated clips: flag likely artifacts, morphing hands, warping. Temporal flicker is NOT reliably provable from sampled frames — say so; `--analyze` freezedetect only catches fully-frozen shots.

## Talking-head protocol

A single-source, single-speaker take (OBS/webcam recording, screen-share
commentary, podcast video). The job is to strip dead air without shredding the
delivery, and hand back an editable timeline.

**Step 1 — measure the audio floor before you cut. Never trust the default.**
The `--silence-db` default of `-30` assumes a hot, normalized track. Real OBS and
USB-mic recordings often peak around `-18 dB` with speech living at `-25` to
`-40 dB`, which puts a `-30 dB` gate *inside the speech band* — it will classify
most of the talking as silence and produce a shredded, unusable timeline.

```bash
ffmpeg -hide_banner -nostats -i "take.mp4" -map 0:a:0 -af volumedetect -f null - 2>&1 | grep -E "mean_volume|max_volume"
```

Then sweep a few thresholds and pick where the curve flattens — that knee is the
real noise floor, below the quietest speech:

```bash
for DB in -35 -40 -45 -50 -55; do
  echo -n "${DB}dB "
  ffmpeg -hide_banner -nostats -i "take.mp4" -map 0:a:0 \
    -af "silencedetect=noise=${DB}dB:d=0.6" -f null - 2>&1 |
    grep -o "silence_duration: [0-9.]*" | awk '{s+=$2} END {printf "%.1fs silence\n", s}'
done
```

**Sanity check the result before exporting.** For an unscripted single-speaker
take, removable dead air normally lands somewhere between **5% and 25% of
runtime** — a fluent speaker who barely pauses sits at the low end, and that is a
real result, not a failure. The signal that the threshold is *wrong* is a wildly
high number: if the detector claims 50%+ of a talking video is silence, it is
gating inside the speech band — go lower. A number under ~2% usually means the
gate is below the noise floor — go higher. Report the percentage you landed on
rather than tuning until you hit a target.

**Step 2 — cut with the measured values and generous padding.** Padding is what
keeps breaths and word tails intact; `0.25s` is a good floor for speech, and a
`--cut-min` of `0.4` stops the timeline filling with sub-half-second nicks that
read as glitches rather than edits.

```bash
python3 "$SKILL_DIR/scripts/watch.py" "take.mp4" \
  --detail efficient --analyze --export fcp7-cut \
  --silence-db -45 --min-silence 0.6 --cut-pad 0.25 --cut-min 0.4 \
  --out-dir "<Footage Folder>/take Cut Notes/analysis" \
  --out "<Footage Folder>/take Cut Notes/report.md"
```

Frames are cheap value on a static talking head — `efficient` is the right
detail. Bump it only when the take includes screen-share or B-roll segments you
actually need to see.

**Step 3 — the editorial pass is yours, not the detector's.** Silence removal is
mechanical; it cannot hear a false start. Read the transcript and log, as
timestamps in `CUT-NOTES.md`, the things the gate will never catch: restarts and
re-takes of the same line, verbal fillers, tangents that break the throughline,
and any place the speaker says "let me start over." Recommend them; do not
silently bake them into the XML, because the user is the one who decides whether
a tangent stays.

**Step 4 — deliver per the hard rules above:** `take.cut.xml` in the footage
folder root, everything else in `take Cut Notes/`, no rendered MP4. Report the
before/after runtime and the parameters used, so the cut is reproducible.

## Token efficiency

Frames dominate cost: ~80 frames @512px ≈ 50–80k image tokens; transcript is cheap. Bumping `--resolution` to 1024 ~4× the per-frame cost — only when needed. If you already watched a video this session, **don't re-run** — answer from what's in context.

## Clean up

The report prints a working directory. For a **throwaway pass** — a one-off "what
is this video about", a QA look, a URL you won't revisit — delete it when the
user won't ask follow-ups: `rm -rf <dir>`.

**Never delete the work dir of a delivered edit.** If the job produced a
timeline, the work dir is `analysis/` inside the notes folder and it is part of
the deliverable — see "Where the deliverables go" above.

## Security & Permissions

- Runs `yt-dlp` / `ffmpeg` / `ffprobe` locally. yt-dlp only requests public data (no login, no cookies).
- **Transcription is local by default** — the audio never leaves the machine unless the user passes `--transcribe cloud`. Only the extracted audio (never the video) is sent, and only to the provider whose key is set (`api.groq.com` or `api.openai.com`).
- Reads keys from the environment or `~/.config/claude-cuts-video/.env` (mode 0600) and never logs them.
- Never auto-installs packages or Whisper models — it reports what's missing and how to fix it.
- Writes frames/audio/transcript to a working directory; clean it up when done.

Review the scripts before first use to verify behavior.
