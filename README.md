# Claude Cuts Video

**Claude watches your talking-head video and cuts out the dead air — into a tightened timeline for your editor.**

Point it at a local file (or a URL): it transcribes locally, finds the dead air and scene changes, and exports a **cut timeline** you drop straight into DaVinci Resolve or Premiere. It can also just *watch* — answer questions about any video from real frames plus a transcript.

**Local-first and private:** transcription runs on *your* machine. No API key required, and your audio never leaves your computer unless you explicitly opt into cloud transcription.

> _Claude Cuts Video is an independent community project. It is not affiliated with, endorsed by, or an official product of Anthropic; "Claude" refers to the assistant it's built to work with._

---

## Why it's different

- **🔒 Local-first transcription.** Uses the Whisper already on your machine (whisper.cpp or openai-whisper). No key, no cloud, private by default. Cloud (Groq/OpenAI) is an opt-in fallback.
- **🛑 No auto-install.** It inspects your setup and tells you exactly what to install — it never silently runs `brew install`, and it never downloads a Whisper model behind your back.
- **🎬 Production/QA modes.** Built for people who *make* video, not just watch it: render-QA, hook analysis, pacing, continuity, AI-shot evaluation.

## Install

**Prerequisites** (Claude Cuts Video never installs these for you — here are the commands):

```bash
# macOS
brew install ffmpeg yt-dlp
# transcription (pick one): a local Whisper…
pipx install openai-whisper && whisper --model base.en <any-file>   # one-time model cache
#   …or set a cloud key instead (optional):  export GROQ_API_KEY=...
```

`yt-dlp` is only needed for URLs — local files just need `ffmpeg`.

**Claude Code**
```
/plugin marketplace add FuFicFac/claude-cuts-video
/plugin install watch@claude-cuts-video
```

**Agent Skills (Codex, Cursor, Copilot, …)**
```
npx skills add FuFicFac/claude-cuts-video -g
```

**Manual:** clone the repo and symlink `skills/watch/` into your agent's skills directory.

## Usage

```bash
/watch https://youtu.be/abc123 what's the main argument?
/watch ./my-render.mp4 check this cut for problems
/watch talk.mp4 --start 2:15 --end 2:45          # zoom into a section
/watch promo.mp4 --analyze --detail balanced      # + measured black/freeze/silence
/watch clip.mp4 --transcribe local                # force fully-private transcription
```

## Editor markers (DaVinci Resolve first-class)

Turn any watched video into timeline markers — scene cuts, dead-air, and transcript
points — for your editor:

```bash
/watch my-cut.mov --export fcp7-cut
```

`fcp7-cut` automatically runs signal analysis and writes a tightened timeline
next to the video (`my-cut.mov` → `my-cut.cut.xml`). Use `fcp7-xml` for an uncut
timeline with markers (`my-cut.markers.xml`). Existing exports are never
overwritten; a numbered filename is used instead. Premiere (`premiere-csv`) and
Final Cut (`fcpxml`) are supported too — see
[`docs/EDITOR-INTEGRATION.md`](docs/EDITOR-INTEGRATION.md).

Those exports are single-source timelines. For combined multi-source edits,
especially timelines that reuse clips, use the documented Resolve scripting
workflow and verify the result in the target Resolve version before calling it
editor-ready.

### Where the output lands

The timeline is written **into the footage's own folder, right beside the
clips** — not into a subfolder, and not into a temp dir. An FCP7 XML separated
from the media it references imports offline in Resolve, forces a manual relink,
and can crash on the relink. Everything else from the job — report, cut notes,
and the preserved `analysis/` work dir with frames and transcript — belongs in
one subfolder inside that same folder:

```text
My Footage/
  take.mp4
  take.cut.xml          ← import this
  take Cut Notes/
    README.md  CUT-NOTES.md  report.md
    analysis/           ← frames, transcript, report.json — reuse, don't delete
```

Point `--out-dir` at that subfolder up front; `--export` always writes beside the
source regardless, so the split falls out on its own.

The deliverable is the **XML, not a render.** The skill will not produce an MP4
unless you explicitly ask for one — you fine-cut from the originals.

## Talking-head cleanup: measure before you cut

The `--silence-db` default of `-30` assumes a hot, normalized track. OBS and
USB-mic recordings often peak near `-18 dB` with speech living between `-25` and
`-40 dB`, which puts a `-30 dB` gate *inside the speech band* — it flags the
talking as silence and shreds the timeline. Measure first:

```bash
ffmpeg -hide_banner -nostats -i take.mp4 -map 0:a:0 -af volumedetect -f null - 2>&1 | grep volume
```

then sweep `silencedetect` thresholds and take the knee where the total stops
moving. On a real 10:40 take the default produced 252 cuts and called 86% of the
video silent; at a measured `-45 dB` it produced 21 cuts and 7.7%. Full procedure
in the skill's **Talking-head protocol**.

## Production / QA modes

Point it at footage *you* made:

- **render-qa** — measured black/dropped frames, frozen video, dead air (via `--analyze`), plus an eyeball pass for legibility and spec match.
- **hook-analysis** — the first 3–10 seconds: does it stop the scroll?
- **pacing-review** — scene-change density; static drags and rapid-cut fatigue.
- **continuity-check** — does the set/subject hold shot-to-shot (great for AI-generated sequences)?
- **talking-head-cleanup** — dead-air cut candidates + filler/restarts from the transcript.
- **screen-recording-diagnosis** — step-by-step UI states for tutorials and bug repros.
- **ai-shot-eval** — flag artifacts and warping in generated clips.

Each mode is honest about what it *measures* vs what it *judges* — it won't claim a measurement it can't make.

## Privacy

Transcription is **local by default**. Your audio only leaves your machine if you pass `--transcribe cloud`, and then only the extracted audio (never the video) goes to the provider whose key you set. Keys are read from your environment or `~/.config/claude-cuts-video/.env` and are never logged.

## How it works

1. **Acquire** — `yt-dlp` downloads a URL (or resolves your local file) and pulls native captions.
2. **Frames** — `ffmpeg` extracts scene-aware or keyframe JPEGs, auto-scaled to a token budget, with near-duplicate frames dropped.
3. **Transcript** — captions if present, else local Whisper, else (opt-in) cloud Whisper.
4. **Report** — Claude reads the frames and transcript together and answers you.

## Credits / Prior art

Claude Cuts Video is an independent, local-first adaptation of the video-skill pattern introduced by [`bradautomates/claude-video`](https://github.com/bradautomates/claude-video) (MIT, © Bradley Bonanno). We borrowed its design — the pipeline shape, frame budgets, scene threshold, and dedup approach — and reimplemented it with local-first transcription, no auto-install, production-QA modes, and editor marker export. Thanks to that project.

## License

MIT © 2026 Ekello Harrid
