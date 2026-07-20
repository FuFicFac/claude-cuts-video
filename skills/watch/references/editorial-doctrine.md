# Editorial Doctrine — cutting real footage into a real edit

Read this when Claude Cuts is being used to **build an edit** (not just watch/QA a single clip) — a documentary, travel piece, recap, montage, or any assembly of the user's own footage. `watch` gives you eyes and a transcript; this is what to *do* with them. The delivery rules here are the point of the whole tool: the output must be something the user can keep editing, not a locked render.

## The core model — every clip is two assets

A source clip is a **picture asset** and a **voice/audio asset**, graded independently and split freely. A shaky handheld shot with a great spoken line is an A-grade *voice* asset even if it's a C-grade *picture* asset — lift the audio, lay it over stronger B-roll from elsewhere. Internalizing this unlocks most of the techniques below.

## Lifted narration — look for it FIRST when the footage is the user's own

Before scripting anything or reaching for TTS, hunt the footage for the user's **own recorded voice**. People narrate while they shoot — explaining a place mid-walk, reacting behind the camera, telling the story to whoever's along. That is narration that already exists: authentic cadence, real emotion, no uncanny valley. Authentic lifted voice beats fabricated TTS for first-person material, every time.

Discovery procedure during review:
1. **Transcribe everything** with word-level timestamps. Prefer sibling audio files (below) over the embedded track.
2. **Inventory every clean spoken window**: verbatim text, in–out times, speaker, delivery quality (sincere / playful / flat), and any profanity or content flags. This is the VO cut sheet.
3. **Grade voice separately from picture.** Windows where audio-grade > picture-grade are prime lift candidates — the voice carries a beat while different B-roll carries the picture, so the speaker's face never needs to be on screen.
4. **Assign lifted windows over B-roll** at the beats they serve; note each in the edit plan as `VO (lifted, src clip @ in–out)` so provenance survives to the conform.
5. Reserve actual on-camera sync for beats that earn it (a win, a direct-address joke, a toast).

Fall back to scripted/TTS narration only when no usable lifted window covers a beat — and TTS needs the user's explicit OK.

## Sibling audio files — use them as media identity, with handles

Many cameras write a **separate, full-length, frame-synced audio file** next to each clip (DJI: `DJI_*_D.WAV` beside every `DJI_*_D.MP4`; higher quality than the in-container track). When present:
- Use them for all **audio correlation** work — clean-audio-vs-clean-audio matching is far more accurate than matching against a mix.
- Make each VO/dialogue clip on the timeline reference the **full sibling file with an in/out set on it**, never a pre-cut extract. Then a clip edge drags **both directions** — recover the breath before a line or the trail-off after. Audio handles, same principle as picture handles. A baked extract has nothing past its edges; if a speech got clipped, the editor is stuck.
- ⚠ Full-file handles can extend into content flagged in the cut sheet (a curse two seconds before the good line). Carry the profanity/content map into the handoff so the editor knows where each edge is safe.

## Documentary grammar — techniques to hunt for at plan stage

These are opportunities you find in the transcript, frames, and shot logs, then notate in the edit plan so the conform executes them.

- **J-cuts / L-cuts (default transition grammar, all edit types).** J-cut: next scene's audio starts *before* its picture (lead 1–2.5s) — the most documentary-feeling move there is. L-cut: outgoing audio continues *under* the incoming picture (a laugh or line trailing over the next shot). Every lifted-VO placement is a J-cut candidate; every completed line/laugh is an L-cut candidate. Notate `J: <src> leads Ns` / `L: <src> trails Ns`. Possible only because audio is delivered split — never bake an overlap into a premix.
- **Nat-sound swells.** Let the footage's own sound (a wave, a tunnel echo, an "oh wow") play alone 2–4s at scene heads before ducking under narration. `NAT UP: <moment> (Ns)`.
- **Audio bridges.** Carry a bed (ocean, room tone) across a location change so the cut feels continuous over a picture jump. Beds span the transition as their own clips.
- **Cutaways / jump-cut concealment.** A lifted-VO passage from one talking source needs B-roll over any repeated setup. Hunt shot logs for detail shots (hands, food, signs) captured near each talking moment.
- **Match cuts.** Shared exit-direction, motion, or shape between two shots (round scoop → round headlight). One or two per piece; don't force it.
- **Arrival grammar.** New location = wide establishing → signage/detail → people reacting. Break the order when a reaction is the star.
- **Callbacks / runners.** Scan the whole transcript for phrases repeated across the shoot. Plant the first early, pay one off late. A callback in the closing minute beats any graphic.
- **Cold opens.** Check whether a later high point can open as a 5–15s tease before the title. The opener usually should *not* be chronological.
- **Readable-text breakouts (plaques, markers, signs, menus).** When the shooter holds on legible informational text, they want that information in the piece. Read it from the actual frames (verify across several frames; high-res sources are usually fully legible), transcribe verbatim into the shot log, then design a breakout — escalating only as the moment earns it: **(1)** an inlay panel that types/fades the text on while real footage keeps playing; **(2)** a full-screen designed interlude over a treated still (a frame from the footage itself); **(3)** for a genuine historical beat, a generated **still** background evoking the era with the plaque's text as foreground typography. The captured shot always plays first; the breakout supplements. `TEXT-BREAKOUT (tier N): <subject> — src <clip@tc>`.
- **Holds / silence as punctuation.** After a big beat, hold picture with nat/ambience only — no VO, no music swell — for 3–6s. `HOLD:`. Trust the footage.

## Content-type scoping — don't over-edit a talking head

The full grammar above is for **documentary / travel / journey pieces** (multi-location, the trip is the story). It is **not** for **talking-head content** (direct-to-camera, YouTube-style, interviews, podcasts): there the person is the piece — keep it clean, no nat swells / plaque breakouts / arrival grammar / cold-open restructuring / interlude graphics unless specifically asked. **The one universal exception: J-cuts and L-cuts apply to every edit type.** When content type is ambiguous (a sit-down shot *during* a trip), ask one question before designing the grammar.

## The delivery contract — "editable" is a promise, not a file extension

The output of an edit is **not a flat render**. A flat render is a preview; the deliverable is a timeline the user finishes themselves. "Editable" means all three of:

1. **Original camera/source media on the timeline** — never re-encoded selects or a concatenated master — cut with source in/outs and **1–2s handles** so clips extend, not just trim. Preserve the camera-original filename as media identity (see the `watch` SKILL.md rules on this); map proxies separately.
2. **Audio split by role onto separate tracks** — nat sound per clip, VO/narration, music, ambience each on its own track as individual, per-clip-levelable clips. **Never a flattened premix as the timeline's audio.** If a reference mix exists, it's preview material only. Wrong relative levels in a premix (narration under nat that's louder than it) is exactly the failure this prevents.
3. **Graphics as one alpha clip per element** (ProRes 4444 / alpha-capable), each animating from t=0, individually movable — never one timeline-length overlay reel.

### The Resolve Package (self-contained handoff)

Deposit the edit as **one folder that travels with its media**, so the timeline is never orphaned from the files that built it:

```
<Project>-Resolve-Package/
  README-FIRST.md            ← how to open, what to expect (track counts, duration)
  VIDEO-EDIT-HANDOFF.md      ← narrative, EDL, VO cut sheet, profanity/content map
  Timeline/                  ← live-exported .drp + .drt + fcpxml + Timeline-Map.csv
  Media/                     ← the camera originals used (+ any retimed selects, labeled)
  Audio/  Dialogue-Clips · Ambience-Clips · Dialogue-Source-WAVs · Stems(reference only)
  Graphics/                  ← individual alpha clips
  Docs/                      ← manifest.json + live-import verification
```

Build the timeline live in Resolve (per `resolve_multisource_timeline.py`) and **verify by live import** before calling it done — expected unique sources in the Media Pool, expected video/audio edits, every item linked, expected markers, a visible frame, a saved project. If the live check wasn't run, label it "structurally valid, Resolve import unverified." The Timeline-Map.csv should carry the `J:` / `L:` / `NAT UP:` / `HOLD:` design notes per event, so the editor sees the intent, not just positions.

## Hard limits for naturalistic pieces

- **No AI-generated video.** Not as filler, not as coverage patches, not one shot. If coverage is missing, cut around it or hold a real frame. (Image *generation* is permitted only as clearly-designed **stills** for historical/informational breakouts — roughly one per piece — never passed off as captured footage.)
- **Profanity / content is a levels problem, not a discard problem.** Granular audio control exists so a hot word can be cut around, dimmed, or bleeped. Flag each option in the plan rather than throwing away an otherwise great take.
- **Preserve provenance.** EDL, VO cut sheet, frame-match data, and content flags travel in the handoff. An edit you can't trace back to source isn't finished.
