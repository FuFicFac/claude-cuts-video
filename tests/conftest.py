"""Shared test fixtures. No network; the video fixture is built with ffmpeg."""
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "watch" / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_fixture  # noqa: E402


@pytest.fixture(scope="session")
def fixture_video(tmp_path_factory):
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not installed")
    out = tmp_path_factory.mktemp("media") / "fixture.mp4"
    make_fixture.make(str(out))
    return str(out)
