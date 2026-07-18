#!/usr/bin/env python3
"""Claude Cuts Video — entry point.

Download/resolve a video, extract auto-scaled frames, get a transcript
(captions → local Whisper → cloud, per policy), and print a Markdown report to
stdout. The agent then Reads each frame path to see the video.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

import analyze as analyze_mod  # noqa: E402
import export as export_mod  # noqa: E402
from acquire import acquire, is_url  # noqa: E402
from frames import (DEFAULT_FPS_CEILING, FAST_FPS_CEILING, extract,  # noqa: E402
                    format_time, parse_time, parse_timestamps)  # noqa: F401
from probe import probe  # noqa: E402
from report import build_json, build_markdown  # noqa: E402
from transcribe import transcribe  # noqa: E402

DETAIL_CAPS = {"transcript": None, "efficient": 50, "balanced": 100, "thorough": None}


def _source_fingerprint(source: str, url: bool) -> str:
    """A stable identity for the source, so reruns land in the same work dir.

    Local files are keyed by resolved path + size + mtime (a re-encode or a
    different file gets a fresh dir); URLs are keyed by the source string.
    """
    if url:
        return f"url:{source}"
    try:
        p = Path(source).expanduser().resolve()
        st = p.stat()
        return f"file:{p}:{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return f"path:{source}"


def stable_workdir(source: str, url: bool) -> Path:
    """Deterministic work dir for a source.

    Keyed on source identity only (NOT on --detail/--start/--end): the extracted
    audio and whisper transcript cover the whole file regardless of the frame
    detail or focus range, so a rerun — even a focused one — can reuse a prior
    run's completed transcription instead of repeating a long GPU job.
    """
    h = hashlib.sha1(_source_fingerprint(source, url).encode()).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"watch-{h}"


def write_manifest(work: Path, source: str, url: bool) -> None:
    """Record what a work dir belongs to, for discoverability after a crash."""
    manifest = {
        "source": source,
        "fingerprint": _source_fingerprint(source, url),
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    try:
        (work / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    except OSError:
        pass


def available_export_path(target: Path) -> Path:
    """Return target, or a numbered sibling when target already exists."""
    if not target.exists():
        return target
    for n in range(2, 10000):
        candidate = target.with_name(f"{target.stem}-{n}{target.suffix}")
        if not candidate.exists():
            return candidate
    raise SystemExit(f"could not find a free export filename beside {target}")


def main() -> int:
    ap = argparse.ArgumentParser(prog="watch", description="Give Claude eyes for video.")
    ap.add_argument("source")
    ap.add_argument("--detail", choices=list(DETAIL_CAPS), default="balanced")
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--timestamps")
    ap.add_argument("--max-frames", type=int, default=None)
    ap.add_argument("--resolution", type=int, default=512)
    ap.add_argument("--fps", type=float, default=None)
    ap.add_argument("--allow-fast", action="store_true")
    ap.add_argument("--transcribe", choices=["auto", "local", "cloud", "off"], default="auto")
    ap.add_argument("--whisper-model", default=None)
    ap.add_argument("--cloud", choices=["groq", "openai"], default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--out", default=None,
                    help="Also write the Markdown report to this path (crash-safe copy).")
    ap.add_argument("--no-dedup", action="store_true")
    ap.add_argument("--analyze", action="store_true")
    ap.add_argument("--silence-db", type=float, default=-30)
    ap.add_argument("--min-silence", type=float, default=0.5)
    ap.add_argument("--cut-pad", type=float, default=0.2)
    ap.add_argument("--cut-min", type=float, default=0.3)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--export", choices=["xml", "resolve-edl", "premiere-csv", "fcpxml", "fcp7-xml", "fcp7-cut"],
                    default=None, help="Editor output. fcp7-cut = a tightened timeline "
                    "with dead air removed (automatically enables analysis). "
                    "fcp7-xml = full clip + markers.")
    ap.add_argument("--export-types", default=None,
                    help="Comma list of marker types to export (default: scene,silence,speech).")
    args = ap.parse_args()
    if args.export == "fcp7-cut" and not args.analyze:
        print("[watch] fcp7-cut requires signal analysis — enabling --analyze",
              file=sys.stderr)
        args.analyze = True
    if args.min_silence < 0 or args.cut_pad < 0 or args.cut_min < 0:
        raise SystemExit("--min-silence, --cut-pad, and --cut-min must be non-negative")

    detail = args.detail
    max_frames = args.max_frames if args.max_frames is not None else DETAIL_CAPS[detail]
    if max_frames is not None and max_frames < 1:
        raise SystemExit("--max-frames must be > 0")
    fps_ceiling = FAST_FPS_CEILING if args.allow_fast else DEFAULT_FPS_CEILING
    cues = parse_timestamps(args.timestamps)

    url = is_url(args.source)

    work = Path(args.out_dir).expanduser().resolve() if args.out_dir \
        else stable_workdir(args.source, url)
    reused = work.is_dir() and any(work.iterdir())
    work.mkdir(parents=True, exist_ok=True)
    write_manifest(work, args.source, url)
    note = " (reusing prior run's work dir)" if reused else ""
    print(f"[watch] working dir: {work}{note}", file=sys.stderr)
    need_frames = detail != "transcript" or bool(cues)

    dl = {"video_path": None, "audio_path": None, "subtitle_path": None,
          "info": {}, "downloaded": False}
    video_path = None

    if url:
        if need_frames:
            print("[watch] downloading video via yt-dlp…", file=sys.stderr)
            dl = acquire(args.source, work / "download", want_video=True)
        else:
            print("[watch] fetching captions/metadata via yt-dlp…", file=sys.stderr)
            dl = acquire(args.source, work / "download", want_video=False)
        video_path = dl.get("video_path")
    else:
        dl = acquire(args.source, work / "download", want_video=True)
        video_path = dl.get("video_path")

    if video_path:
        meta = probe(video_path)
    else:
        meta = {"duration": float((dl.get("info") or {}).get("duration") or 0.0),
                "width": None, "height": None, "codec": None, "has_audio": False, "fps": None}
    duration = meta["duration"]

    start = parse_time(args.start)
    end = parse_time(args.end)
    if start is not None and start < 0:
        raise SystemExit("--start must be non-negative")
    if start is not None and end is not None and end <= start:
        raise SystemExit("--end must be greater than --start")
    if duration > 0 and start is not None and start >= duration:
        raise SystemExit(f"--start {start:.1f}s is past end of video ({duration:.1f}s)")
    focused = start is not None or end is not None

    frames, fmeta = [], {}
    if need_frames and video_path:
        frames, fmeta = extract(
            video_path, work / "frames", detail=detail, resolution=args.resolution,
            max_frames=max_frames, fps=args.fps, fps_ceiling=fps_ceiling,
            start=start, end=end, timestamps=args.timestamps, dedup=not args.no_dedup)

    segments, tsource = [], "none"
    if args.transcribe != "off":
        tv_path = video_path
        if tv_path is None and url and args.transcribe in ("auto", "local", "cloud"):
            if not dl.get("subtitle_path"):
                print("[watch] no captions — downloading audio for Whisper…", file=sys.stderr)
                adl = acquire(args.source, work / "download", want_video=True, audio_only=True)
                tv_path = adl.get("audio_path")
                dl["info"] = dl.get("info") or adl.get("info")
        segments, tsource = transcribe(
            tv_path, policy=args.transcribe, model=args.whisper_model,
            cloud_backend=args.cloud, subtitle_path=dl.get("subtitle_path"),
            start=start, end=end, out_dir=work)

    analysis = None
    if args.analyze and video_path:
        print("[watch] running signal analysis…", file=sys.stderr)
        analysis = analyze_mod.analyze(
            video_path, silence_db=args.silence_db, min_silence=args.min_silence)

    long_warning = None
    if duration > 600 and not focused and detail not in ("transcript", "thorough"):
        long_warning = (f"This is a {int(duration // 60)}-minute video; frame coverage is sparse "
                        f"at `{detail}` detail. Re-run with --start/--end to zoom in, or "
                        "--detail thorough to keep every scene-change frame.")

    ctx = {
        "source": args.source, "info": dl.get("info") or {}, "duration": duration,
        "detail": detail, "focused": focused, "start": start, "end": end,
        "frames": frames, "frame_meta": fmeta, "frames_dir": str(work / "frames"),
        "segments": segments, "transcript_source": tsource, "analysis": analysis,
        "long_warning": long_warning, "work_dir": str(work),
    }

    md = build_markdown(ctx)
    report_data = build_json(ctx)
    # Persist to the work dir BEFORE printing to stdout, so a wrapper that dies
    # after transcription completes still leaves a recoverable report on disk
    # rather than only an orphaned whisper_out.json. (args.json is retained for
    # back-compat; the JSON sidecar is now always written.)
    (work / "report.md").write_text(md, encoding="utf-8")
    (work / "report.json").write_text(json.dumps(report_data, indent=2), encoding="utf-8")
    if args.out:
        out_report = Path(args.out).expanduser()
        out_report.parent.mkdir(parents=True, exist_ok=True)
        out_report.write_text(md, encoding="utf-8")
        print(f"[watch] wrote report → {out_report}", file=sys.stderr)
    print(md)

    if args.export:
        types = ([t.strip() for t in args.export_types.split(",") if t.strip()]
                 if args.export_types else None)
        fps_val = meta.get("fps") or 30.0
        text = export_mod.export(
            report_data, fmt=args.export, types=types, fps=fps_val,
            cut_pad=args.cut_pad, cut_min=args.cut_min)
        suffix = export_mod.FORMATS[args.export][0]
        if not url:
            source = Path(args.source).expanduser().resolve()
            target = source.with_name(f"{source.stem}.{suffix}")
        else:
            target = work / suffix
        out_path = available_export_path(target)
        if out_path != target:
            print(f"[watch] {target} already exists; writing {out_path.name} instead",
                  file=sys.stderr)
        out_path.write_text(text, encoding="utf-8")
        print(f"[watch] wrote {args.export} markers → {out_path}", file=sys.stderr)
        if args.export == "fcp7-cut":
            preview = export_mod.cut_preview(
                report_data, pad=args.cut_pad, min_removable=args.cut_min)
            print(f"[watch] cut preview: {preview}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
