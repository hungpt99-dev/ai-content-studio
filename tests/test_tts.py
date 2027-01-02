"""TTS adapter tests using a synthetic WAV producer; no external credentials."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app import config as settings
from app.services import tts


def _wav(path: Path, seconds: float = 1.0) -> None:
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
         "-ar", "44100", "-ac", "1", str(path)],
        check=True,
    )


def test_none_provider_reports_disabled(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(settings, "TTS_PROVIDER", "none")
    with pytest.raises(tts.TTSError) as exc:
        tts.synthesize_text("hello", tmp_path / "out.wav")
    assert exc.value.code == "tts_provider_disabled"


def test_missing_espeak_reports_engine_missing(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(settings, "TTS_PROVIDER", "espeak")
    monkeypatch.setattr(tts.shutil, "which", lambda _name: None)
    with pytest.raises(tts.TTSError) as exc:
        tts.synthesize_text("hello", tmp_path / "out.wav")
    assert exc.value.code == "tts_engine_missing"


def test_openai_provider_requires_credential(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(settings, "TTS_PROVIDER", "openai")
    monkeypatch.setattr(settings, "TTS_API_KEY", "")
    with pytest.raises(tts.TTSError) as exc:
        tts.synthesize_text("hello", tmp_path / "out.wav")
    assert exc.value.code == "tts_credential_missing"


def test_storyboard_synthesis_pads_scenes_and_concats(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(settings, "TTS_PROVIDER", "espeak")
    monkeypatch.setattr(settings, "TTS_VOICE", "en-us")

    def fake_synthesize(text: str, out_path: Path) -> None:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        _wav(out_path, 0.4)

    monkeypatch.setattr(tts, "synthesize_text", fake_synthesize)
    result = tts.synthesize_storyboard(
        content_id="tts-test",
        storyboard={"scenes": [
            {"dur": 1.5, "narration": "First scene"},
            {"dur": 2.0, "subtitle": "Second scene"},
        ]},
        audio_root=tmp_path / "audio",
    )
    assert result["ok"] is True
    assert result["scene_count"] == 2
    assert result["tts_status"] == "synthesized"
    assert abs(result["duration_seconds"] - 3.5) < 0.01
    audio = Path(result["audio_path"])
    assert audio.is_file() and audio.stat().st_size > 0
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(audio)],
        capture_output=True, text=True, check=True,
    )
    assert abs(float(probe.stdout.strip()) - 3.5) < 0.05
