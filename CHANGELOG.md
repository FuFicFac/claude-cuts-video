# Changelog

## 0.3.0

- **Deliverable layout is now a hard rule in the skill.** For any local-source
  edit: the importable timeline (`*.cut.xml` / `*.markers.xml` / EDL) goes in the
  **footage folder root, beside the clips**, and everything else — report, cut
  notes, and the `analysis/` work dir — goes in **one subfolder inside that same
  folder**. An XML separated from its media imports offline in Resolve, forces a
  manual relink, and crashes on it.
- **`analysis/` is a preserved artifact, not scratch.** Frames and transcript are
  the expensive part of a job; keeping them lets another pass re-cut without
  re-watching or re-transcribing. "Clean up" now applies only to throwaway
  Q&A/QA passes.
- **XML, never a render.** Documented as a hard rule: the editable timeline is
  the deliverable. Render a video file only on an explicit request.
- **Added the talking-head protocol.** A full four-step procedure replacing the
  one-line QA-mode bullet: measure the audio floor with `volumedetect` and a
  threshold sweep *before* cutting, because the `--silence-db -30` default sits
  inside the speech band of a typical OBS/USB-mic recording and shreds the
  timeline; sanity-check the removal percentage; cut with measured values and
  `--cut-pad 0.25`; then do the false-start/filler pass by hand.
- **Fixed FCP7 `pathurl` form** — now `file:///…` instead of
  `file://localhost/…`, in both the marker and cut exporters.
- Documented the Resolve scripting-API path (env vars, `--preflight-only`) as the
  default for multi-source timelines instead of one-step XML import.

## 0.2.1

- **Crash-safe, resumable transcription.** The work dir is now stable per source
  (derived from file identity) instead of a random tmp dir, so re-running the
  same command on the same video reuses the prior run's work dir. A completed
  `whisper_out.json` (and the extracted `audio.mp3`) are reused on rerun, so a
  long local GPU transcription is never repeated because the wrapper process
  died before printing. `report.md` and `report.json` are now always written to
  the work dir *before* stdout, leaving a recoverable report on disk. Added
  `--out PATH` for a crash-safe copy of the report outside the work dir.

## 0.2.0

- Added `fcp7-cut` tightened timelines with automatic, tunable silence analysis
  and a stderr cut preview.
- Fixed silent-video audio links, fractional-frame-rate marker drift, and
  inaccurate cloud transcription chunk seeks.
- Namespaced editor exports and preserved existing files with incremented
  filenames.
- Documented all editor formats, expanded regression coverage, and added
  Python 3.10–3.12 CI plus Ruff linting.

## 0.1.0 — initial release

- **Local-first transcription.** Native captions → local Whisper (whisper.cpp or openai-whisper) → cloud, in that order. Cloud is opt-in and only used when a key is present. `--transcribe local` never touches the network.
- **No auto-install.** `doctor.py` reports capabilities and copy-paste fixes; it never installs a package. Local Whisper never triggers a silent model download — an uncached model is refused with a fetch hint.
- **Frame extraction.** Scene-aware (balanced/thorough), fast keyframe (efficient), and uniform fallback for static clips. Perceptual (luma) dedup drops near-identical frames.
- **Focus mode** (`--start/--end`) with denser sampling, **transcript-cue frames** (`--timestamps`), and a **fast-action** ceiling (`--allow-fast`).
- **Measured signal analysis** (`--analyze`): black/dropped frames, frozen video, and dead-air detection via ffmpeg — so the production/QA modes can make honest, measured claims.
- **Production/QA modes** in the skill: render-qa, hook-analysis, pacing-review, continuity-check, talking-head-cleanup, screen-recording-diagnosis, ai-shot-eval — each labelled measured vs heuristic.
- **Editor marker export** (`--export`): DaVinci Resolve EDL (primary), Premiere CSV, Final Cut FCPXML (experimental), and a generic markers XML. Scene cuts, dead-air, and transcript segments become colored, timecoded markers. For a local video the marker file is written **next to the source with the same basename** (`clip.mp4` → `clip.edl`). Marker frames are made unique so none collide on import; transcript text is sanitized of XML-illegal characters. See `docs/EDITOR-INTEGRATION.md`.
- Host-agnostic skill packaging (Claude Code + Codex manifests). Offline, deterministic test suite.
