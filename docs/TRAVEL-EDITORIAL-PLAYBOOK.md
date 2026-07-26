# Travel Editorial Playbook — Claude Cuts Video

How to apply documentary and creator editorial styles to travel footage using `/watch`.
Written for the **director model** (the one making editorial calls). Mechanics — running
`watch.py`, exports, re-runs — are delegated per the Delegation section of SKILL.md.
The director reads the raw transcript and **all frames** at full fidelity; that is the job.

**Deliverable = XML, never a render.** This pipeline ends at a validated XML timeline
referencing the originals (+ selects list). Do NOT render an MP4 unless ej explicitly
asks for one in that request. See the "Deliverable default" HARD RULE in SKILL.md.

Sourced from research on documentary modes (Nichols), travel creator techniques,
cinemetrics/ASL data, and professional doc post workflow (2026-07). Numbers marked
**[sourced]** have citations in the research; others are practitioner consensus.

---

## The four styles

Pick one per project (or per section — Bourdain-style pieces alternate between two).
Each style defines: the feel, the structure, the measurable parameters `/watch` can
enforce, and the judgment rules the director applies while reading frames.

### 1. VÉRITÉ WANDER — observational / fly-on-the-wall

The place speaks for itself. Long takes, ambient sound, no narration, story *found* in the edit.

- **Feel:** raw intimacy; viewer forgets there's a camera.
- **ASL target:** 8–20s+. Long takes predominate; editing preserves lived time.
- **Silence policy — silence is content.** Only cut true dead air:
  `--analyze --silence-db -50 --min-silence 2.5 --cut-pad 0.5`
  (professional dead-air flag is –50 dB / 2s+ **[sourced]**; vérité tolerates more)
- **Structure:** chronology mostly respected; juxtaposition creates meaning, not VO.
- **Director judgment rules:** protect unguarded human moments even when "nothing happens";
  no jump cuts — bridge removals with B-roll or cut-on-action; keep ambient audio continuous
  across cuts (L-cuts, 1–2s overlaps); never cut a moment mid-ritual (food prep, prayer, craft).
- **Kill test:** if a shot needs narration to justify itself, it's the wrong shot for this style.

### 2. ESSAY ROUTE — Bourdain-style expository/participatory

Narrated journey. Food/activity as the entry point to place, politics, people. The signature
is **alternation**: contemplative long takes ↔ kinetic montage.

- **Feel:** curious, authored, warm authority.
- **ASL target:** bimodal — interview/meal/reflection takes 10–30s **[sourced]**;
  market/street/transit montage 1–3s. Overall lands ~4–7s.
- **Silence policy — keep the beats, cut the air:**
  `--analyze --silence-db -40 --min-silence 1.0 --cut-pad 0.25`
  (preserve intentional 0.5–1s pauses for emphasis **[sourced]**, strip longer)
- **Structure:** radio cut first (see Pipeline below). VO and interview audio form the spine;
  visuals get laid over it. Edit by narrative purpose, not chronology.
- **Director judgment rules:** every montage needs a reason (time passage, arrival energy,
  cultural density) — flag montage runs that are just "pretty leftovers"; J-cut into every
  location change (destination's ambient audio leads 0.5–2s); end sections on a reflection
  beat, not an action beat.
- **Kill test:** if a section can't be summarized as one sentence of the essay, it's padding.

### 3. VISUAL POEM — Baraka/Kolder cinematic

No narration. Music is the structure; meaning comes from visual association across places.

- **Feel:** meditative, awed, timeless.
- **ASL target:** 5–12s, chosen by visual impact, not information. Establishing/landscape
  holds 3–6s minimum (brain needs 2–5s to orient in a new space **[sourced]**).
- **Silence/transcript policy:** transcript usually irrelevant — run `--transcribe off`.
  Do NOT auto-cut silence; there is no "dead air" in this style.
- **Structure:** thematic arcs (ritual → landscape → human scale → ritual), match cuts
  across geographies (circular pan sunset → circular pan sunrise), transitions carry
  structural weight (Kolder): time-lapse and drone shots as mortar between locations.
- **Director judgment rules:** sequence by visual rhyme — composition, color, motion
  direction; a shot earns its place by what it *rhymes with*, not what it shows; grade
  consistency matters more here than anywhere (flag color mismatches in QA).
- **Honesty note:** music-beat sync is **[heuristic]** — `/watch` cannot detect downbeats.
  The director marks cut points; beat-alignment happens in the NLE.
- **Kill test:** would this shot survive with the music muted? If it only works because
  of the track, it's filler.

### 4. KINETIC VLOG — Neistat-school

Personality-first, music-first, jump cuts as a feature. Continuous thought across locations.

- **Feel:** urgent, charming, handmade.
- **ASL target:** 2–4s; montage runs 1–3s; B-roll clips 3–7s **[sourced]**.
- **Silence policy — aggressive:**
  `--analyze --silence-db -35 --min-silence 0.4 --cut-pad 0.1`
  then `--export fcp7-cut` for the tightened radio-cut spine.
- **Structure:** hook in ≤8s (3s for short-form) **[sourced]**; "continuous thought" —
  start a sentence in Location A, finish it in Location B; abrupt mid-sentence cut-offs
  are legal and good; end with a reflection-to-camera.
- **Director judgment rules:** jump cuts are the grammar — don't smooth them; cut the
  instant information lands, not when the sentence ends; speed-ramp transit, hold on faces;
  every 20–30s of talk needs a visual palate cleanse (B-roll ratio 20–40% **[sourced]**).
- **Kill test:** run hook-analysis (`--start 0 --end 10 --allow-fast`) — if the first
  frame + first sentence don't stop the scroll, restructure before polishing anything else.

---

## The pipeline — pro doc workflow mapped onto /watch

Professional post runs: **log → selects → paper edit/radio cut → assembly → rough → fine.**
`/watch` implements each stage. Delegation per SKILL.md: Haiku runs commands, director judges.

**Stage 1 — LOG (the watch pass).**
Haiku runs `watch.py <clip> --detail thorough --analyze` per source clip.
Director reads the full frame set + raw transcript for each clip. This *is* the logging
pass: for every clip note subject, location, emotional beat, best-take flags, B-roll vs
A-roll. (Doc reality check: expect ~1 min of final per 20 min shot **[sourced]** — log
accordingly, don't precious-hoard.)

**Stage 2 — PAPER EDIT / RADIO CUT.**
The transcript is the paper-edit surface. Director arranges the story in text first —
quotes, VO anchors, nat-sound moments — into narrative order (by purpose, not chronology).
For talk-driven styles (Essay Route, Kinetic Vlog) this is a true radio cut: the audio
spine must work with the screen off before any visuals are placed.

**Stage 3 — SELECTS → ASSEMBLY.**
Director writes the selects CSV (source, in/out, story-beat label). Haiku runs
`resolve_multisource_timeline.py selects.csv --media-root … --timeline-name …`
to build the stringout/assembly in Resolve. Discipline: assembly ≤140% of target
length **[sourced]** — a 10-min piece gets a ≤14-min assembly.

**Stage 4 — PACING PASS.**
Haiku re-runs `/watch` on the exported rough render; director checks scene-change
density against the style's ASL target [measured-ish] and the alternation pattern
(Essay Route: are contemplative and kinetic sections actually alternating?).
Flag: any static stretch > 2× style ASL without an intentional reason.

**Stage 5 — QA.**
render-qa mode on the final render: `--analyze --export-types scene,silence,speech,black,frozen`.
[measured]: black/frozen frames, residual dead air. [heuristic]: grade consistency
(especially Visual Poem), text legibility, hook check.

---

## Marker taxonomy (Resolve, via resolve_markers.py)

No industry standard exists **[sourced]** — this is the house standard; keep it consistent:

| Color  | Meaning                                        |
|--------|------------------------------------------------|
| Green  | Select / best take                             |
| Yellow | B-roll candidate                               |
| Red    | Dead air / cut candidate (from `--analyze`)    |
| Purple | Hook candidate                                 |
| Cyan   | Transition opportunity (match cut, whip, mask) |
| Orange | VO anchor (transcript moment driving narration)|
| Blue   | Scene change (tool default)                    |

---

## Numbers cheat sheet

| Parameter                  | Vérité Wander | Essay Route      | Visual Poem   | Kinetic Vlog |
|----------------------------|---------------|------------------|---------------|--------------|
| ASL target                 | 8–20s+        | 10–30s / 1–3s    | 5–12s         | 2–4s         |
| `--silence-db`             | -50           | -40              | (no auto-cut) | -35          |
| `--min-silence`            | 2.5           | 1.0              | —             | 0.4          |
| `--cut-pad`                | 0.5           | 0.25             | —             | 0.1          |
| Hook window                | n/a           | ≤10s             | ≤10s visual   | ≤8s (3s SF)  |
| B-roll ratio               | ambient-led   | 30–40%           | ~100%         | 20–40%       |
| J/L-cut overlap            | 1–2s          | 0.5–2s           | n/a           | 0.5–1s       |
| Establishing hold          | natural       | 2–5s             | 3–6s min      | 2–3s         |
| Jump cuts                  | never         | bridge with B-roll| never        | core grammar |
| Transcript                 | context only  | the spine        | off           | the spine    |

---

## Honesty boundaries (inherits SKILL.md's honesty rule)

- **[measured]:** silence/dead-air spans, black/frozen frames, scene-change density.
- **[heuristic]:** everything editorial — style adherence, hook strength, montage
  justification, visual rhyme, grade consistency, beat sync. Say so when reporting.
- ASL numbers here are targets from genre data, not laws — the director's eye overrules
  the table when the footage argues back.
