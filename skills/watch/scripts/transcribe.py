#!/usr/bin/env python3
"""Transcription: native captions first, then local Whisper, then cloud.

Local-first and private by default. The local path NEVER triggers a model
download — an uncached model raises NoTranscript instead. Cloud is used only
when policy allows AND a key is present. Pure stdlib for the cloud POST.
"""
from __future__ import annotations

import io
import json
import math
import mimetypes
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
import urllib.error
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from frames import parse_time  # noqa: E402,F401  (shared time helper, no cycle)

CONFIG_ENV = Path.home() / ".config" / "claude-cuts-video" / ".env"

GROQ_ENDPOINT = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = "whisper-large-v3"
OPENAI_ENDPOINT = "https://api.openai.com/v1/audio/transcriptions"
OPENAI_MODEL = "whisper-1"
MAX_UPLOAD_BYTES = 24 * 1024 * 1024

_MODEL_RANK = ["large-v3", "large-v2", "large", "medium.en", "medium",
               "small.en", "small", "base.en", "base", "tiny.en", "tiny"]

TS_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})[.,](\d{3})\s+-->\s+(\d{2}):(\d{2}):(\d{2})[.,](\d{3})")
TAG_RE = re.compile(r"<[^>]+>")


class NoTranscript(Exception):
    pass


# ------------------------------------------------------------------ captions
def _vtt_seconds(h, m, s, ms) -> float:
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def captions_to_segments(vtt_path: str) -> list[dict]:
    text = Path(vtt_path).read_text(encoding="utf-8", errors="ignore")
    lines = text.splitlines()
    segs: list[dict] = []
    i = 0
    while i < len(lines):
        m = TS_RE.match(lines[i])
        if not m:
            i += 1
            continue
        start = _vtt_seconds(*m.groups()[:4])
        end = _vtt_seconds(*m.groups()[4:])
        i += 1
        cue = []
        while i < len(lines) and lines[i].strip():
            cleaned = TAG_RE.sub("", lines[i]).strip()
            if cleaned:
                cue.append(cleaned)
            i += 1
        joined = " ".join(cue).strip()
        if joined:
            segs.append({"start": round(start, 2), "end": round(end, 2), "text": joined})
        i += 1
    return _collapse(segs)


def _collapse(segs: list[dict]) -> list[dict]:
    out: list[dict] = []
    for seg in segs:
        if out and seg["text"] == out[-1]["text"]:
            out[-1]["end"] = seg["end"]
            continue
        if out and seg["text"].startswith(out[-1]["text"] + " "):
            out[-1]["text"] = seg["text"]
            out[-1]["end"] = seg["end"]
            continue
        out.append(seg)
    return out


def filter_range(segments, start, end) -> list[dict]:
    if start is None and end is None:
        return segments
    lo = start if start is not None else float("-inf")
    hi = end if end is not None else float("inf")
    return [s for s in segments if s["end"] >= lo and s["start"] <= hi]


def format_transcript(segments) -> str:
    out = []
    for s in segments:
        t = int(s["start"])
        out.append(f"[{t // 60:02d}:{t % 60:02d}] {s['text']}")
    return "\n".join(out)


# ------------------------------------------------------------------ audio
def _extract_audio(video_path: str, out_path: Path, *, wav: bool) -> Path:
    # Reuse a prior extraction in the same (source-keyed) work dir instead of
    # re-decoding — cheap insurance that makes a resumed run start faster.
    if out_path.exists() and out_path.stat().st_size > 0:
        print(f"[watch] reusing extracted audio {out_path.name}", file=sys.stderr)
        return out_path
    if shutil.which("ffmpeg") is None:
        # transcribe() must never hard-exit; treat as "no transcript" instead.
        raise NoTranscript("ffmpeg not available for audio extraction")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    codec = (["-ar", "16000", "-ac", "1"] if wav
             else ["-acodec", "libmp3lame", "-ar", "16000", "-ac", "1", "-b:a", "64k"])
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
           "-i", str(Path(video_path).resolve()), "-vn", *codec, str(out_path.resolve())]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        raise NoTranscript(f"audio extraction failed: {r.stderr.strip()}")
    return out_path


# ------------------------------------------------------------------ local whisper
def cached_models() -> dict:
    """What can be used WITHOUT a download. Never triggers a fetch."""
    result = {"openai-whisper": [], "whisper.cpp": []}
    cache = Path.home() / ".cache" / "whisper"
    if cache.is_dir():
        result["openai-whisper"] = sorted(p.stem for p in cache.glob("*.pt"))
    ggml_dirs = [Path.home() / ".local" / "share" / "whisper",
                 Path.home() / "Library" / "Application Support",
                 Path.cwd() / "models"]
    seen = []
    for d in ggml_dirs:
        if d.is_dir():
            for p in d.rglob("ggml-*.bin"):
                seen.append(str(p))
    result["whisper.cpp"] = seen
    return result


def _pick_openai_model(models: list[str], requested: str | None) -> str | None:
    if requested and requested in models:
        return requested
    for m in _MODEL_RANK:
        if m in models:
            return m
    return models[0] if models else None


def _pick_ggml(models: list[str], requested: str | None) -> str | None:
    if requested and Path(requested).is_file() and requested.endswith(".bin"):
        return requested
    return models[0] if models else None


def local_whisper(audio_path: str, model: str | None = None) -> list[dict]:
    cache = cached_models()
    cli = shutil.which("whisper-cli") or shutil.which("whisper-cpp")
    ggml = _pick_ggml(cache["whisper.cpp"], model)
    if cli and ggml:
        return _run_whisper_cpp(cli, ggml, audio_path)
    if shutil.which("whisper"):
        chosen = _pick_openai_model(cache["openai-whisper"], model)
        if chosen is None:
            raise NoTranscript(
                f"whisper model '{model or 'default'}' not cached; fetch once with "
                f"'whisper --model {model or 'base.en'} <file>' or pass --whisper-model "
                f"with a cached one (have: {cache['openai-whisper'] or 'none'})")
        return _run_openai_whisper(chosen, audio_path)
    raise NoTranscript("no local whisper engine found (install whisper.cpp or openai-whisper)")


def _segments_from_cpp(data: dict) -> list[dict]:
    segs = []
    for t in data.get("transcription", []):
        off = t.get("offsets", {})
        text = (t.get("text") or "").strip()
        if text:
            segs.append({"start": round(off.get("from", 0) / 1000.0, 2),
                         "end": round(off.get("to", 0) / 1000.0, 2), "text": text})
    return segs


def _load_completed_cpp_json(out_json: Path) -> list[dict] | None:
    """Return segments from a previously-completed whisper.cpp run, or None.

    whisper.cpp writes this file only after it finishes, so its presence with a
    non-empty transcription means the (40-minute) GPU job already succeeded —
    even if the watch.py wrapper died before printing. Resume from it.
    """
    if not out_json.exists():
        return None
    try:
        data = json.loads(out_json.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None  # partial/corrupt — fall through and re-run
    if not data.get("transcription"):
        return None
    return _segments_from_cpp(data)


def _run_whisper_cpp(cli: str, ggml: str, audio_path: str) -> list[dict]:
    work = Path(audio_path).parent
    stem = str(work / "whisper_out")
    out_json = Path(stem + ".json")
    cached = _load_completed_cpp_json(out_json)
    if cached is not None:
        print(f"[watch] reusing completed whisper output {out_json.name} "
              "(skipping transcription)", file=sys.stderr)
        return cached
    wav = _extract_audio(audio_path, work / "whisper_in.wav", wav=True) \
        if not audio_path.endswith(".wav") else Path(audio_path)
    print(f"[watch] local transcription via whisper.cpp ({Path(ggml).name})…", file=sys.stderr)
    r = subprocess.run([cli, "-m", str(Path(ggml).resolve()), "-f", str(Path(wav).resolve()),
                        "-oj", "-of", stem], capture_output=True, text=True)
    if r.returncode != 0 or not out_json.exists():
        raise NoTranscript(f"whisper.cpp failed: {r.stderr.strip()[:300]}")
    data = json.loads(out_json.read_text(encoding="utf-8"))
    return _segments_from_cpp(data)


def _run_openai_whisper(model: str, audio_path: str) -> list[dict]:
    work = Path(audio_path).parent
    print(f"[watch] local transcription via openai-whisper (model {model}, CPU)…", file=sys.stderr)
    r = subprocess.run(["whisper", str(Path(audio_path).resolve()), "--model", model,
                        "--output_format", "json", "--output_dir", str(work), "--fp16", "False"],
                       capture_output=True, text=True)
    out_json = work / (Path(audio_path).stem + ".json")
    if r.returncode != 0 or not out_json.exists():
        raise NoTranscript(f"openai-whisper failed: {r.stderr.strip()[:300]}")
    data = json.loads(out_json.read_text(encoding="utf-8"))
    return _segments_from_openai(data)


def _segments_from_openai(data: dict) -> list[dict]:
    out = []
    for s in data.get("segments") or []:
        text = (s.get("text") or "").strip()
        if text:
            out.append({"start": round(float(s.get("start") or 0), 2),
                        "end": round(float(s.get("end") or 0), 2), "text": text})
    if not out and (data.get("text") or "").strip():
        out.append({"start": 0.0, "end": 0.0, "text": data["text"].strip()})
    return out


# ------------------------------------------------------------------ keys / cloud
def _read_key(name: str) -> str | None:
    v = os.environ.get(name)
    if v and v.strip():
        return v.strip()
    for path in (CONFIG_ENV, Path.cwd() / ".env"):
        if not path.exists():
            continue
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, _, raw = line.partition("=")
                if k.strip() != name:
                    continue
                raw = raw.strip()
                if len(raw) >= 2 and raw[0] in ("'", '"') and raw[-1] == raw[0]:
                    raw = raw[1:-1]
                return raw or None
        except OSError:
            continue
    return None


def cloud_key(preferred: str | None = None):
    order = (("groq", "GROQ_API_KEY"), ("openai", "OPENAI_API_KEY"))
    if preferred:
        order = tuple(o for o in order if o[0] == preferred)
    for backend, env in order:
        key = _read_key(env)
        if key:
            return backend, key
    return None, None


def _multipart(fields: dict, file_path: Path):
    boundary = f"----WatchBoundary{uuid.uuid4().hex}"
    eol = b"\r\n"
    buf = io.BytesIO()
    for name, value in fields.items():
        buf.write(f"--{boundary}".encode() + eol)
        buf.write(f'Content-Disposition: form-data; name="{name}"'.encode() + eol + eol)
        buf.write(str(value).encode() + eol)
    mime = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    buf.write(f"--{boundary}".encode() + eol)
    buf.write(f'Content-Disposition: form-data; name="file"; filename="{file_path.name}"'.encode() + eol)
    buf.write(f"Content-Type: {mime}".encode() + eol + eol)
    buf.write(file_path.read_bytes() + eol)
    buf.write(f"--{boundary}--".encode() + eol)
    return buf.getvalue(), boundary


def _post(endpoint: str, api_key: str, model: str, audio: Path) -> dict:
    body, boundary = _multipart(
        {"model": model, "response_format": "verbose_json", "temperature": "0"}, audio)
    headers = {"Authorization": f"Bearer {api_key}",
               "Content-Type": f"multipart/form-data; boundary={boundary}",
               "User-Agent": "claude-cuts-video/1.0 (+python-urllib)"}
    ctx = ssl.create_default_context()
    for attempt in range(4):
        try:
            req = Request(endpoint, data=body, headers=headers, method="POST")
            with urlopen(req, timeout=300, context=ctx) as resp:
                return json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            if 400 <= exc.code < 500 and exc.code != 429:
                raise NoTranscript(f"cloud whisper HTTP {exc.code}")
            if attempt == 3:
                raise NoTranscript(f"cloud whisper failed after retries: {exc.code}")
            time.sleep(2.0 * (2 ** attempt))
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt == 3:
                raise NoTranscript("cloud whisper network error")
            time.sleep(2.0 * (attempt + 1))
    raise NoTranscript("cloud whisper exhausted retries")


def cloud_whisper(audio_path: str, backend: str, api_key: str) -> list[dict]:
    endpoint, model = ((GROQ_ENDPOINT, GROQ_MODEL) if backend == "groq"
                       else (OPENAI_ENDPOINT, OPENAI_MODEL))
    audio = Path(audio_path)
    if audio.stat().st_size <= MAX_UPLOAD_BYTES:
        return _segments_from_openai(_post(endpoint, api_key, model, audio))
    segs: list[dict] = []
    n = math.ceil(audio.stat().st_size / MAX_UPLOAD_BYTES)
    dur = _audio_duration(audio)
    step = dur / n if dur else 0
    for i in range(n):
        offset = i * step
        chunk = audio.parent / f"chunk_{i:03d}.mp3"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(audio.resolve()), "-ss", f"{offset:.3f}",
                        "-t", f"{step:.3f}", "-acodec", "libmp3lame",
                        "-ar", "16000", "-ac", "1", "-b:a", "64k", str(chunk)],
                       capture_output=True)
        if chunk.exists():
            try:
                part = _segments_from_openai(_post(endpoint, api_key, model, chunk))
                segs.extend({"start": round(s["start"] + offset, 2),
                             "end": round(s["end"] + offset, 2), "text": s["text"]} for s in part)
            except NoTranscript:
                continue
    if not segs:
        raise NoTranscript("cloud whisper produced no segments")
    return segs


def _audio_duration(audio: Path) -> float:
    if shutil.which("ffprobe") is None:
        return 0.0
    r = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                        "-show_format", str(audio.resolve())], capture_output=True, text=True)
    if r.returncode != 0:
        return 0.0
    return float(json.loads(r.stdout or "{}").get("format", {}).get("duration") or 0.0)


# ------------------------------------------------------------------ orchestrator
def transcribe(video_path, *, policy, model=None, cloud_backend=None,
               subtitle_path=None, start=None, end=None, out_dir):
    """Return (segments, source_label). Never raises — frames-only is valid."""
    out_dir = Path(out_dir)
    if policy == "off":
        return [], "none"

    if subtitle_path and policy in ("auto", "local", "cloud"):
        try:
            segs = captions_to_segments(subtitle_path)
            if segs:
                return filter_range(segs, start, end), "captions"
        except Exception as exc:
            print(f"[watch] caption parse failed: {exc}", file=sys.stderr)

    if not video_path:
        return [], "none"

    try:
        if policy in ("auto", "local"):
            try:
                audio = _extract_audio(video_path, out_dir / "audio.mp3", wav=False)
                segs = local_whisper(str(audio), model)
                if segs:
                    lbl = f"local-whisper:{model or 'auto'}"
                    return filter_range(segs, start, end), lbl
            except NoTranscript as exc:
                print(f"[watch] local whisper unavailable: {exc}", file=sys.stderr)
                if policy == "local":
                    return [], "none"

        if policy in ("auto", "cloud"):
            backend, key = cloud_key(cloud_backend)
            if backend and key:
                audio = _extract_audio(video_path, out_dir / "audio.mp3", wav=False)
                segs = cloud_whisper(str(audio), backend, key)
                if segs:
                    return filter_range(segs, start, end), f"cloud-whisper:{backend}"
            elif policy == "cloud":
                print("[watch] --transcribe cloud but no API key present", file=sys.stderr)
    except NoTranscript as exc:
        print(f"[watch] transcription failed: {exc}", file=sys.stderr)

    return [], "none"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: transcribe.py <video> [--policy auto|local|cloud|off] [--model NAME]", file=sys.stderr)
        raise SystemExit(2)
    video = sys.argv[1]
    policy = "auto"
    model = None
    if "--policy" in sys.argv:
        policy = sys.argv[sys.argv.index("--policy") + 1]
    if "--model" in sys.argv:
        model = sys.argv[sys.argv.index("--model") + 1]
    import tempfile
    segs, label = transcribe(video, policy=policy, model=model,
                             out_dir=Path(tempfile.mkdtemp(prefix="tx-")))
    print(json.dumps({"source": label, "segments": segs}, indent=2))
