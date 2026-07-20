"""Engine tests against the frozen contract. No network."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "skills" / "watch" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import acquire  # noqa: E402
import doctor  # noqa: E402
import export as export_mod  # noqa: E402
import frames  # noqa: E402
import probe as probe_mod  # noqa: E402
import transcribe  # noqa: E402
import watch as watch_mod  # noqa: E402


# --------------------------------------------------------------- probe / frames
def test_probe(fixture_video):
    m = probe_mod.probe(fixture_video)
    assert 11 <= m["duration"] <= 13
    assert m["has_audio"] is True
    assert m["width"] == 1280 and m["height"] == 720


def test_frames_balanced(fixture_video, tmp_path):
    fr, meta = frames.extract(fixture_video, tmp_path / "f", detail="balanced",
                              max_frames=100)
    assert len(fr) >= 1
    assert all(os.path.exists(f["path"]) for f in fr)
    ts = [f["timestamp"] for f in fr]
    assert ts == sorted(ts)


def test_frames_transcript_detail_no_frames(fixture_video, tmp_path):
    fr, _ = frames.extract(fixture_video, tmp_path / "f", detail="transcript",
                           max_frames=None)
    assert fr == []


def test_no_dedup_keeps_more(fixture_video, tmp_path):
    a, _ = frames.extract(fixture_video, tmp_path / "a", detail="balanced",
                          max_frames=100, dedup=True)
    b, _ = frames.extract(fixture_video, tmp_path / "b", detail="balanced",
                          max_frames=100, dedup=False)
    assert len(b) >= len(a)


# --------------------------------------------------------------- fast ceiling
def test_fast_ceiling_can_exceed_default():
    # A 3s clip wants ~12 frames -> 4fps, which the default ceiling caps to 2.0
    # and --allow-fast lets rise. (A 6s clip is budget-bound at 2fps either way.)
    fps_default, _ = frames.auto_fps(3.0, 100, fps_ceiling=frames.DEFAULT_FPS_CEILING)
    fps_fast, _ = frames.auto_fps(3.0, 100, fps_ceiling=frames.FAST_FPS_CEILING)
    assert fps_default <= 2.0
    assert fps_fast > 2.0


# --------------------------------------------------------------- url injection
def test_url_injection():
    assert acquire.is_url("-rf") is False
    assert acquire.is_url("--config") is False
    assert acquire.is_url("https://example.com/v") is True
    assert acquire.is_url("/local/file.mp4") is False


# --------------------------------------------------------------- ffmpeg no "--"
def test_ffmpeg_commands_have_no_dashdash(fixture_video, monkeypatch):
    captured = {}
    real_run = subprocess.run

    def spy(cmd, *a, **k):
        if isinstance(cmd, list) and cmd and cmd[0] in ("ffmpeg", "ffprobe"):
            captured.setdefault("cmds", []).append(cmd)
        return real_run(cmd, *a, **k)

    monkeypatch.setattr(subprocess, "run", spy)
    probe_mod.probe(fixture_video)
    for cmd in captured.get("cmds", []):
        assert "--" not in cmd, f"ffmpeg/ffprobe cmd must not contain '--': {cmd}"
        assert any(str(x).startswith("/") for x in cmd)


# --------------------------------------------------------------- captions
def test_captions_parse_and_collapse(tmp_path):
    vtt = tmp_path / "c.vtt"
    vtt.write_text(
        "WEBVTT\n\n"
        "00:00:00.000 --> 00:00:02.000\nHello <c>there</c>\n\n"
        "00:00:02.000 --> 00:00:04.000\nHello there\n\n"
        "00:00:04.000 --> 00:00:06.000\nHello there world\n\n",
        encoding="utf-8")
    segs = transcribe.captions_to_segments(str(vtt))
    assert segs[0]["text"] == "Hello there world"
    assert segs[0]["start"] == 0.0 and segs[0]["end"] == 6.0


# --------------------------------------------------------------- transcribe policy
def test_transcribe_off(tmp_path):
    segs, label = transcribe.transcribe("x.mp4", policy="off", out_dir=tmp_path)
    assert segs == [] and label == "none"


def test_transcribe_local_no_engine_no_raise(tmp_path, monkeypatch):
    # This machine actually HAS whisper — mock it away so the engine looks absent.
    monkeypatch.setattr(transcribe.shutil, "which", lambda name: None)
    monkeypatch.setattr(transcribe, "cached_models",
                        lambda: {"openai-whisper": [], "whisper.cpp": []})
    fake = tmp_path / "v.mp4"
    fake.write_bytes(b"\x00")
    segs, label = transcribe.transcribe(str(fake), policy="local", out_dir=tmp_path)
    assert segs == [] and label == "none"


def test_model_gate_refuses_uncached(tmp_path, monkeypatch):
    monkeypatch.setattr(transcribe.shutil, "which",
                        lambda n: "/usr/bin/whisper" if n == "whisper" else None)
    monkeypatch.setattr(transcribe, "cached_models",
                        lambda: {"openai-whisper": [], "whisper.cpp": []})
    called = {"ran": False}
    monkeypatch.setattr(transcribe.subprocess, "run",
                        lambda *a, **k: called.__setitem__("ran", True))
    with pytest.raises(transcribe.NoTranscript):
        transcribe.local_whisper(str(tmp_path / "a.mp3"), model="base.en")
    assert called["ran"] is False


def test_policy_local_never_calls_cloud(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_fake")
    monkeypatch.setattr(transcribe, "local_whisper",
                        lambda *a, **k: (_ for _ in ()).throw(transcribe.NoTranscript("nope")))
    monkeypatch.setattr(transcribe, "_extract_audio", lambda *a, **k: Path(a[1]))
    cloud_called = {"v": False}
    monkeypatch.setattr(transcribe, "cloud_whisper",
                        lambda *a, **k: cloud_called.__setitem__("v", True) or [])
    fake = tmp_path / "v.mp4"
    fake.write_bytes(b"\x00")
    segs, label = transcribe.transcribe(str(fake), policy="local", out_dir=tmp_path)
    assert cloud_called["v"] is False
    assert label == "none"


# --------------------------------------------------------------- resume / checkpoint
def test_whisper_cpp_resumes_from_completed_json(tmp_path, monkeypatch):
    # A completed whisper_out.json in the work dir must be reused, NOT re-run.
    audio = tmp_path / "audio.mp3"
    audio.write_bytes(b"\x00")
    (tmp_path / "whisper_out.json").write_text(
        json.dumps({"transcription": [
            {"offsets": {"from": 0, "to": 1500}, "text": "hello world"}]}),
        encoding="utf-8")

    def boom(*a, **k):
        raise AssertionError("whisper.cpp must not run when a completed json exists")

    monkeypatch.setattr(transcribe.subprocess, "run", boom)
    segs = transcribe._run_whisper_cpp("/usr/bin/whisper-cli",
                                       "/models/ggml-base.bin", str(audio))
    assert segs == [{"start": 0.0, "end": 1.5, "text": "hello world"}]


def test_whisper_cpp_ignores_empty_or_corrupt_json(tmp_path):
    # An empty transcription (or corrupt file) is not a valid checkpoint.
    assert transcribe._load_completed_cpp_json(tmp_path / "missing.json") is None
    empty = tmp_path / "empty.json"
    empty.write_text(json.dumps({"transcription": []}), encoding="utf-8")
    assert transcribe._load_completed_cpp_json(empty) is None
    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not json", encoding="utf-8")
    assert transcribe._load_completed_cpp_json(corrupt) is None


def test_extract_audio_reuses_existing(tmp_path, monkeypatch):
    existing = tmp_path / "audio.mp3"
    existing.write_bytes(b"\x00\x01")

    def boom(*a, **k):
        raise AssertionError("ffmpeg must not run when audio already exists")

    monkeypatch.setattr(transcribe.subprocess, "run", boom)
    assert transcribe._extract_audio("v.mp4", existing, wav=False) == existing


def test_stable_workdir_is_deterministic_per_source(tmp_path):
    v1 = tmp_path / "a.mp4"
    v1.write_bytes(b"abc")
    d1 = watch_mod.stable_workdir(str(v1), False)
    assert d1 == watch_mod.stable_workdir(str(v1), False)  # same source → same dir
    v2 = tmp_path / "b.mp4"
    v2.write_bytes(b"abcd")
    assert watch_mod.stable_workdir(str(v2), False) != d1   # different source → different dir
    # URL sources are keyed by the string
    assert (watch_mod.stable_workdir("https://x/v", True)
            == watch_mod.stable_workdir("https://x/v", True))


def test_watch_writes_recoverable_report_sidecar(fixture_video, tmp_path):
    w = tmp_path / "w"
    out = subprocess.run(
        [sys.executable, str(SCRIPTS / "watch.py"), fixture_video,
         "--detail", "balanced", "--transcribe", "off", "--out-dir", str(w)],
        capture_output=True, text=True)
    assert out.returncode == 0
    # report is on disk even if stdout were lost
    assert (w / "report.md").exists()
    assert (w / "report.json").exists()
    assert (w / "report.md").read_text(encoding="utf-8").startswith("# watch:")


# --------------------------------------------------------------- acquire audio-only
def test_acquire_audio_only(tmp_path, monkeypatch):
    out = tmp_path / "dl"
    out.mkdir()

    def fake_run(cmd, *a, **k):
        (out / "video.m4a").write_bytes(b"\x00")
        class R:
            returncode = 0
        return R()

    monkeypatch.setattr(acquire.shutil, "which", lambda n: "/usr/bin/yt-dlp")
    monkeypatch.setattr(acquire.subprocess, "run", fake_run)
    res = acquire.acquire("https://example.com/v", out, want_video=True, audio_only=True)
    assert res["audio_path"] and res["audio_path"].endswith(".m4a")
    assert res["video_path"] is None


def test_acquire_youtube_retries_with_public_android_client(tmp_path, monkeypatch):
    out = tmp_path / "dl"
    calls = []

    def fake_run(cmd, *a, **k):
        calls.append(cmd)
        if "youtube:player_client=android" in cmd:
            (out / "video.mp4").write_bytes(b"\x00")
        class R:
            returncode = 0
        return R()

    monkeypatch.setattr(acquire.shutil, "which", lambda n: "/usr/bin/yt-dlp")
    monkeypatch.setattr(acquire.subprocess, "run", fake_run)
    res = acquire.acquire("https://youtu.be/abc123", out, want_video=True)
    assert res["video_path"] and res["video_path"].endswith(".mp4")
    assert len(calls) == 2
    assert "youtube:player_client=android" not in calls[0]
    assert "youtube:player_client=android" in calls[1]
    assert "best[height<=720]/best" in calls[1]


def test_acquire_non_youtube_failure_does_not_use_youtube_fallback(tmp_path, monkeypatch):
    calls = []

    def fake_run(cmd, *a, **k):
        calls.append(cmd)
        class R:
            returncode = 1
        return R()

    monkeypatch.setattr(acquire.shutil, "which", lambda n: "/usr/bin/yt-dlp")
    monkeypatch.setattr(acquire.subprocess, "run", fake_run)
    with pytest.raises(SystemExit):
        acquire.acquire("https://example.com/video", tmp_path / "dl", want_video=True)
    assert len(calls) == 1
    assert all("youtube:player_client=android" not in cmd for cmd in calls)


# --------------------------------------------------------------- doctor
def test_doctor_report_shape():
    r = doctor.report()
    for k in ("ffmpeg", "ffprobe", "yt_dlp", "capabilities", "gaps", "cloud_key"):
        assert k in r
    for c in ("can_watch_local", "can_watch_urls", "can_transcribe_local", "can_transcribe_cloud"):
        assert isinstance(r["capabilities"][c], bool)


def test_doctor_local_needs_no_ytdlp(monkeypatch):
    real_which = shutil.which
    monkeypatch.setattr(doctor.shutil, "which",
                        lambda n: None if n == "yt-dlp" else real_which(n))
    r = doctor.report()
    if r["ffmpeg"] and r["ffprobe"]:
        assert r["capabilities"]["can_watch_local"] is True
        assert r["capabilities"]["can_watch_urls"] is False


def test_doctor_never_prints_key(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_SUPERSECRET_value")
    r = doctor.report()
    assert "gsk_SUPERSECRET_value" not in json.dumps(r)
    assert r["cloud_key"] == "groq"


# --------------------------------------------------------------- export
_SAMPLE_REPORT = {
    "source": "x.mp4", "info": {"title": "X"}, "duration": 20.0,
    "transcript_source": "captions",
    "frames": [{"timestamp": 0.0, "reason": "first-frame"},
               {"timestamp": 5.0, "reason": "scene-change"}],
    "segments": [{"start": 1.0, "end": 3.0, "text": "hello world"}],
    "analysis": {"silence": [{"start": 3.0, "end": 4.0, "dur": 1.0}],
                 "black": [], "frozen": []},
}


def test_export_xml_parses():
    import xml.dom.minidom as m
    out = export_mod.export(_SAMPLE_REPORT, fmt="xml")
    m.parseString(out)


def test_export_xml_strips_control_chars():
    rpt = dict(_SAMPLE_REPORT)
    rpt["segments"] = [{"start": 1.0, "end": 2.0, "text": "bad\x00\x07text"}]
    import xml.dom.minidom as m
    out = export_mod.export(rpt, fmt="xml")
    m.parseString(out)  # must not raise on control chars
    assert "\x00" not in out and "\x07" not in out


def test_export_resolve_edl_shape():
    edl = export_mod.export(_SAMPLE_REPORT, fmt="resolve-edl", fps=30.0)
    assert edl.startswith("TITLE:")
    assert "|C:ResolveColor" in edl and "|M:" in edl and "|D:" in edl
    assert edl.count("|C:") == 4


def test_export_premiere_csv_header():
    csv_text = export_mod.export(_SAMPLE_REPORT, fmt="premiere-csv", fps=30.0)
    assert csv_text.splitlines()[0] == "Marker Name,Description,In,Out,Duration,Marker Type"


def test_export_fcpxml_parses():
    import xml.dom.minidom as m
    out = export_mod.export(_SAMPLE_REPORT, fmt="fcpxml", fps=30.0)
    m.parseString(out)


def test_kept_segments_removes_dead_air():
    # 10s clip, silence 4-6s -> kept [0,4.2] and [5.8,10] (0.2s pad each side)
    segs = export_mod.kept_segments(10.0, [{"start": 4.0, "end": 6.0}])
    assert len(segs) == 2
    total_kept = sum(b - a for a, b in segs)
    assert total_kept < 10.0  # dead air was removed
    # short pauses below the removable threshold stay in
    segs2 = export_mod.kept_segments(10.0, [{"start": 4.0, "end": 4.3}])
    assert len(segs2) == 1  # nothing removed


def test_kept_segments_merges_overlaps_and_honors_tuning():
    silences = [{"start": 2.0, "end": 5.0}, {"start": 4.0, "end": 7.0},
                {"start": 8.0, "end": 8.5}]
    assert export_mod.removed_segments(
        10.0, silences, pad=0.25, min_removable=0.5) == [(2.25, 6.75)]
    assert export_mod.kept_segments(
        10.0, silences, pad=0.25, min_removable=0.5) == [
            (0.0, 2.25), (6.75, 10.0)]


def test_export_fcp7_cut_requires_analysis(tmp_path):
    source = tmp_path / "silent.mp4"
    source.write_bytes(b"not probed")
    with pytest.raises(SystemExit, match="requires signal analysis"):
        export_mod.export({"source": str(source), "duration": 10.0}, fmt="fcp7-cut")


def test_export_fcp7_cut_silent_video_has_no_audio_links(tmp_path, monkeypatch):
    import xml.dom.minidom as m
    source = tmp_path / "silent.mp4"
    source.write_bytes(b"not probed")
    monkeypatch.setattr(export_mod, "_probe_media", lambda path: {
        "width": 1280, "height": 720, "fps": 29.97, "duration": 10.0,
        "has_audio": False, "audio_rate": "48000",
    })
    report = {"source": str(source), "duration": 10.0,
              "analysis": {"silence": [{"start": 3.0, "end": 5.0}]}}
    doc = m.parseString(export_mod.export(report, fmt="fcp7-cut"))
    for link in doc.getElementsByTagName("link"):
        media = link.getElementsByTagName("mediatype")
        assert not media or media[0].firstChild.data != "audio"
    assert not doc.getElementsByTagName("audio")


def test_export_fcp7_cut(fixture_video):
    import xml.dom.minidom as m
    rpt = {"source": fixture_video, "info": {"title": "cut"}, "duration": 12.0,
           "analysis": {"silence": [{"start": 3.0, "end": 6.0}], "black": [], "frozen": []}}
    out = export_mod.export(rpt, fmt="fcp7-cut")
    doc = m.parseString(out)
    clips = doc.getElementsByTagName("clipitem")
    assert len(clips) >= 2                     # cut into multiple segments
    seq_dur = int(doc.getElementsByTagName("duration")[0].firstChild.data)
    assert seq_dur < int(round(12.0 * 24))     # timeline is shorter than the source


def test_export_fcp7_xml(fixture_video):
    import xml.dom.minidom as m
    rpt = {"source": fixture_video, "info": {"title": "fix"}, "duration": 12.0,
           "frames": [{"timestamp": 0.0, "reason": "first-frame"},
                      {"timestamp": 4.0, "reason": "scene-change"}],
           "segments": [{"start": 1.0, "end": 3.0, "text": "hello"}],
           "analysis": {"silence": [{"start": 5.0, "end": 6.0}], "black": [], "frozen": []}}
    out = export_mod.export(rpt, fmt="fcp7-xml", types=["scene", "silence", "speech"])
    doc = m.parseString(out)                       # well-formed xmeml
    assert doc.getElementsByTagName("xmeml")
    assert doc.getElementsByTagName("clipitem")    # references the media
    assert doc.getElementsByTagName("marker")      # carries markers
    assert "pathurl" in out


def test_export_types_filter():
    edl = export_mod.export(_SAMPLE_REPORT, fmt="resolve-edl", types=["scene"], fps=30.0)
    assert edl.count("|C:") == 2
    assert "|M:Dead air" not in edl


def test_tc_roundtrip():
    tc = export_mod.tc_from_seconds(65.5, 30.0)
    assert tc == "00:01:05:15"


def test_non_integer_fps_uses_true_frame_position():
    tc = export_mod.tc_from_seconds(3600.0, 29.97)
    assert abs(export_mod.frames_from_tc(tc, 29.97) - 107892) <= 1
    assert export_mod.unique_frame_positions([{"start": 3600.0}], 29.97) == [107892]


def test_edl_no_frame_collisions():
    # two markers on the SAME start frame must be nudged apart in the EDL
    rpt = {"frames": [{"timestamp": 0.0, "reason": "first-frame"}],
           "segments": [{"start": 0.0, "end": 4.0, "text": "hi"}],
           "analysis": {"silence": [{"start": 0.0, "end": 1.0}], "black": [], "frozen": []}}
    import re as _re
    edl = export_mod.export(rpt, fmt="resolve-edl", fps=30.0)
    rec_ins = _re.findall(r"^\d{3}\s+001\s+V\s+C\s+(\S+)", edl, _re.M)
    assert len(rec_ins) == len(set(rec_ins)), f"duplicate record TCs: {rec_ins}"


def test_unique_frame_positions_strictly_increasing():
    ms = [{"start": 0.0}, {"start": 0.0}, {"start": 0.0}, {"start": 1.0}]
    pos = export_mod.unique_frame_positions(ms, 30.0)
    assert pos == sorted(pos) and len(pos) == len(set(pos))


def test_available_export_path_increments_without_overwrite(tmp_path):
    target = tmp_path / "clip.markers.xml"
    target.write_text("original", encoding="utf-8")
    (tmp_path / "clip.markers-2.xml").write_text("second", encoding="utf-8")
    assert watch_mod.available_export_path(target) == tmp_path / "clip.markers-3.xml"
    assert target.read_text(encoding="utf-8") == "original"


# --------------------------------------------------------------- e2e
def test_watch_e2e(fixture_video, tmp_path):
    out = subprocess.run(
        [sys.executable, str(SCRIPTS / "watch.py"), fixture_video,
         "--detail", "balanced", "--transcribe", "off", "--out-dir", str(tmp_path / "w")],
        capture_output=True, text=True)
    assert out.returncode == 0
    md = out.stdout
    assert "# watch:" in md and "## Frames" in md and "## Transcript" in md
    for line in md.splitlines():
        line = line.strip()
        if line.startswith("- `/") and ".jpg`" in line:
            path = line.split("`")[1]
            assert os.path.exists(path), f"missing frame {path}"


def test_watch_fcp7_cut_auto_enables_analysis(fixture_video, tmp_path):
    out = subprocess.run(
        [sys.executable, str(SCRIPTS / "watch.py"), fixture_video,
         "--detail", "transcript", "--transcribe", "off",
         "--out-dir", str(tmp_path / "w"), "--export", "fcp7-cut"],
        capture_output=True, text=True)
    assert out.returncode == 0
    assert "fcp7-cut requires signal analysis" in out.stderr
    assert Path(fixture_video).with_name("fixture.cut.xml").exists()
