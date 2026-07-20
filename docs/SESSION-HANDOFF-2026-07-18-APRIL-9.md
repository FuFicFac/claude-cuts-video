# Claude Cuts Session Handoff — April 9 Travel Edit

## Current editorial truth

The current April 9 edit is the DJI-only Resolve timeline:

`April 9, 2025 - Bruges to Paris - DJI ONLY CORRECTED`

It was built and checked through the supported Resolve scripting API in
DaVinci Resolve Studio 21.0.0b.20, project `Brugges to paris`.

- 43 linked video edits
- 43 linked audio edits
- 29 unique DJI sources
- 14 repeated source uses preserved
- 14 blue voiceover markers
- project saved
- no Blackmagic footage included
- visual UI confirmation was still pending because the Mac was locked

Do not replace this with the older Blackmagic-plus-DJI timeline. That earlier
timeline is preserved as useful history but is chronologically superseded.

## Source and analysis locations

DJI source folder:

`/Volumes/New Home/Crucial Backup /Dji/Europe Longbeach and Vegas/DCIM/DJI_001`

Analysis root:

`/Volumes/New Home/Crucial Backup /Dji/Europe Longbeach and Vegas/DCIM/DJI_001/Claude Cuts Analysis - 2025-04-09`

Blackmagic source and proxies:

- originals: `/Volumes/Panther/BMPCC6KPRO Europe  2025 PT 1`
- proxies: `/Volumes/Panther/BMPCC6KPRO Europe  2025 PT 1/Proxy`

The DJI pass analyzed 38 April 9 MP4s individually. Each per-clip folder keeps
its transcript, breakdown, contact sheet, manifest, Markdown/JSON report, and
transcription work files. The combined transcript is
`2025-04-09-all-transcripts.md`.

## Authoritative current deliverables

Under the analysis root:

- `2025-04-09-narrative-selects.csv` — corrected DJI-only edit map
- `VOICEOVER-PLAN.md` — 14 marker positions, purposes, and narration text
- `import_corrected_april9_timeline_to_resolve.py` — corrected timeline builder
- `RESOLVE-IMPORT-VERIFICATION-DJI-ONLY-CORRECTED.txt` — live API check
- `BLACKMAGIC-DATE-AUDIT-REVISED.csv` — revised camera-batch conclusions
- `Blackmagic Next-Day Audit/INDEX.md` — full 76-clip next-batch audit index
- `RESOLVE-XML-IMPORT-POSTMORTEM.md` — relinking failure and prevention contract

The blue Resolve markers contain the voiceover purpose and full draft. One
marker deliberately says to hold narration and let the tunnel movement play.

## Chronology correction

An initial inferred camera-clock offset assigned the Blackmagic February 22
batch, `A003_02220008_C240.braw` through `A003_02220212_C276.braw`, to April 9.
Those 37 clips visually show a Bruges guided walking tour and brewery visit.
Family chronology established that tour as the day before departure, so the
batch is now assigned to April 8 with high confidence.

The immediately following February 23 batch,
`A003_02231640_C277.braw` through `A003_02232334_C352.braw`, contains 76 clips.
Every clip was checked at its midpoint, with detailed Claude Cuts passes on
representative start, middle, and end clips. The batch shows daytime Paris
sightseeing: Eiffel Tower, Trocadéro, Tuileries, Louvre grounds, and the pyramid.
It is likely April 10, after the April 9 evening arrival, but that replacement
date remains a medium-confidence inference.

The strong conclusion is narrower: neither Blackmagic batch belongs to the
April 9 Bruges-to-Paris departure-day sequence. No camera originals were
re-dated, renamed, moved, or modified. The old date-offset CSV was preserved
and marked superseded rather than silently overwritten.

## Superseded combined timeline

The first combined story used 14 Blackmagic sources plus 29 DJI sources:

- 57 selections
- 43 unique sources
- 14 repeated source uses
- 17 voiceover markers
- duration `00:19:15:10`

It eventually worked in Resolve as:

`April 9, 2025 - Bruges to Paris - ONLINE MASTER`

That timeline is technically valid and remains preserved, but its Blackmagic
chronology is wrong. The project-specific combined builders now stop with a
superseded warning so they cannot accidentally recreate it:

- `build_combined_deliverables.py`
- `import_combined_timeline_to_resolve.py`

## Resolve relinking failure and fix

The original FCP7 XML import produced Resolve's dialog:

> 43 of 43 clips were not yet found.

All XML paths existed. Selecting the exact source folders did not help. A flat
symlink bridge did not help. Early decorated clip names were incorrect and were
fixed to exact filenames, but that was not the root cause. In Resolve 21 beta,
the one-step multi-source XML path still failed media discovery, and import or
batch creation could collapse 57 intended selections to the 43 unique sources.

The reliable construction path was:

1. preload every unique source into the Media Pool;
2. create an empty timeline;
3. append each CSV row individually using that source's reported frame rate;
4. add voiceover markers;
5. verify expected video, audio, marker, and link counts;
6. confirm a visible online frame when the UI is available; and
7. save the project.

The reusable implementation is:

`skills/watch/scripts/resolve_multisource_timeline.py`

For future work, XML parsing and file existence prove structure only. Before a
live Resolve check, use the exact description: “structurally valid FCP7 XML;
Resolve import unverified.”

## BRAW and proxy boundary

Blackmagic proxies were used for reliable visual inspection and mapped back to
the BRAW originals by filename. This is not the same as decoding or analyzing
the raw image data. Preserve the BRAW filename as media identity and store the
proxy path separately. Use companion/original audio only when it is directly
readable. Do not rename originals to simplify the mapping.

## YouTube / Resolve plugin research

The MrAlexTech video
`https://youtu.be/tnAbDj-9CvQ` was analyzed after the default yt-dlp path failed
with a reload/SABR player-client error. A public Android client retry with a
conservative 720p format succeeded without cookies, login, or tokens. The
Claude Cuts acquisition script now performs that one retry automatically for
YouTube only.

The 6:35 demo showed:

1. local real-time face/object detection and censoring;
2. automatic cursor-follow zoom and click effects; and
3. one-click still-image subject cutout for thumbnails.

The cutout was demonstrated on a still image on Resolve's Edit page. The Photo
page was mentioned as context; the video did not demonstrate a custom Photo-page
panel.

The recommended product direction is a `Claude Cuts Resolve Panel` built first
as a Workflow Integration panel plus Resolve scripting and the local Claude
Cuts engine. Its first useful features should be selected-clip/timeline
analysis, transcripts and story beats, selects-timeline construction,
voiceover markers/scripts, chronology mismatch flags, location cards/maps, and
a thumbnail helper. Fusion templates can provide graphics. Native OpenFX work
for real-time detection, censoring, cursor tracking, or cutouts should come
later; it is substantially more expensive than the already-proven timeline
intelligence.

Installed Resolve developer surfaces checked during the session:

- Workflow Integration Plugins: Studio-only Electron panels under
  Workspace > Workflow Integrations
- Resolve scripting API: edit/media/cut/fusion/color/fairlight/deliver
  surfaces; installed docs did not expose a `photo` page through
  `OpenPage`/`GetCurrentPage`
- OpenFX SDK samples: C++ with CPU/Metal/CUDA/OpenCL routes
- Fusion Fuses, Templates, and OGraf

No Resolve panel or OpenFX plugin was built in this session. That is documented
as the next product direction, not a completed feature.

## Skill changes made from this session

The canonical skill is:

`/Volumes/New Home/Dev/claude-cuts-video/skills/watch`

Synced shared-workspace copies are:

- `/Users/lastresort/Library/CloudStorage/Dropbox/D Second Brain/Skills/watch`
- `/Users/lastresort/Library/CloudStorage/Dropbox/D Second Brain/Skills/claude-cuts-video`

They now document:

- automatic public Android-client recovery for failed YouTube acquisition;
- explicit BRAW/proxy analysis boundaries and original-media identity;
- evidence-based multi-camera date auditing with confidence and superseded maps;
- single-source XML versus multi-source Resolve scripting rules;
- exact filename identity fields;
- row-by-row preservation of repeated source uses; and
- live Resolve acceptance checks before “Resolve-ready” claims.

The canonical repository also contains the generic multi-source Resolve builder,
the acquisition fallback implementation, tests, and the editor-integration
documentation. These changes were intentionally left uncommitted unless the
user separately asks for a commit or push.
