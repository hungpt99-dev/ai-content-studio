"""Configurable text-to-speech adapter.

Providers:
  espeak      local espeak-ng/espeak CLI (packaged in the Docker image; voice/speed configurable)
  piper       local piper-tts Python module plus TTS_PIPER_MODEL voice file
  openai      OpenAI-compatible /audio/speech endpoint (TTS_API_KEY, TTS_BASE_URL, TTS_MODEL, TTS_VOICE)
  elevenlabs  ElevenLabs /v1/text-to-speech/{voice} endpoint (TTS_API_KEY, TTS_VOICE voice id)
  none        disabled; returns an explicit error instead of faking a voice

TTS_PROVIDER and TTS_VOICE come from validated environment settings. No API keys are
logged or returned. Storyboard audio is written under RENDERS_DIR/audio so the renderer
can mux it into the final video.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from .. import config as settings


class TTSError(Exception):
    def __init__(self, code: str, message: str, status: int = 503):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _provider() -> str:
    return str(settings.TTS_PROVIDER or "none").strip().lower()


def provider_configured() -> bool:
    provider = _provider()
    if provider == "none":
        return False
    if provider in {"espeak", "piper"}:
        return True
    if provider in {"openai", "elevenlabs"}:
        return bool(settings.TTS_API_KEY)
    return False


def _run(cmd: list[str], timeout: int = 180) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        raise TTSError("tts_engine_unavailable", f"required executable not found: {cmd[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise TTSError("tts_timeout", f"TTS command timed out after {timeout}s") from exc


def _http_post(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int = 120) -> bytes:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "ai-content-studio/1.0", **headers},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:500]
        raise TTSError("tts_provider_failed", f"TTS provider HTTP {exc.code}: {body}") from exc
    except Exception as exc:
        raise TTSError("tts_provider_unreachable", f"TTS provider unreachable: {exc}") from exc


def _synthesize_espeak(text: str, out_path: Path) -> None:
    binary = shutil.which("espeak-ng") or shutil.which("espeak")
    if not binary:
        raise TTSError("tts_engine_missing", "espeak-ng/espeak is not installed")
    result = _run([
        binary,
        "-v", str(settings.TTS_VOICE),
        "-s", str(settings.TTS_SPEED),
        "-w", str(out_path),
        "--", text,
    ])
    if result.returncode != 0 or not out_path.is_file() or out_path.stat().st_size == 0:
        raise TTSError("tts_failed", f"espeak failed: {result.stderr[-500:]}")


def _synthesize_piper(text: str, out_path: Path) -> None:
    model = Path(str(settings.TTS_PIPER_MODEL or ""))
    if not str(settings.TTS_PIPER_MODEL or "").strip() or not model.is_file():
        raise TTSError("tts_voice_missing", "TTS_PIPER_MODEL must point to an existing piper voice model")
    result = _run([sys.executable, "-m", "piper", "--model", str(model), "--output_file", str(out_path), "--", text])
    if result.returncode != 0 or not out_path.is_file() or out_path.stat().st_size == 0:
        raise TTSError("tts_failed", f"piper failed: {result.stderr[-500:]}")


def _synthesize_openai(text: str, out_path: Path) -> None:
    if not settings.TTS_API_KEY:
        raise TTSError("tts_credential_missing", "TTS_API_KEY is required for the openai TTS provider")
    base_url = (settings.TTS_BASE_URL or "https://api.openai.com/v1").rstrip("/")
    payload = {
        "model": settings.TTS_MODEL or "gpt-4o-mini-tts",
        "voice": settings.TTS_VOICE,
        "input": text,
        "response_format": "wav",
    }
    audio = _http_post(f"{base_url}/audio/speech", payload, {"Authorization": f"Bearer {settings.TTS_API_KEY}"})
    if not audio:
        raise TTSError("tts_provider_failed", "TTS provider returned an empty audio body")
    out_path.write_bytes(audio)


def _synthesize_elevenlabs(text: str, out_path: Path) -> None:
    if not settings.TTS_API_KEY:
        raise TTSError("tts_credential_missing", "TTS_API_KEY is required for the elevenlabs TTS provider")
    voice_id = str(settings.TTS_VOICE or "").strip()
    payload = {"text": text, "model_id": settings.TTS_MODEL or "eleven_multilingual_v2"}
    audio = _http_post(
        f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
        payload,
        {"xi-api-key": settings.TTS_API_KEY, "Accept": "audio/mpeg"},
    )
    if not audio:
        raise TTSError("tts_provider_failed", "TTS provider returned an empty audio body")
    out_path.write_bytes(audio)


_PROVIDERS = {
    "espeak": (_synthesize_espeak, ".wav"),
    "piper": (_synthesize_piper, ".wav"),
    "openai": (_synthesize_openai, ".wav"),
    "elevenlabs": (_synthesize_elevenlabs, ".mp3"),
}


def synthesize_text(text: str, out_path: Path) -> None:
    """Render one text clip with the configured provider."""
    text = (text or "").strip()
    if not text:
        raise TTSError("tts_empty_text", "No text was provided for speech synthesis", 422)
    provider = _provider()
    if provider == "none" or provider not in _PROVIDERS:
        raise TTSError("tts_provider_disabled", "TTS is disabled; set TTS_PROVIDER to a configured provider")
    fn, _suffix = _PROVIDERS[provider]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fn(text, out_path)


def _normalize_clip(raw: Path, out_wav: Path, duration: float) -> None:
    result = _run([
        "ffmpeg", "-y", "-v", "error", "-i", str(raw),
        "-af", f"apad,atrim=0:{duration:.3f}",
        "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav),
    ], timeout=300)
    if result.returncode != 0 or not out_wav.is_file() or out_wav.stat().st_size == 0:
        raise TTSError("tts_audio_normalize_failed", result.stderr[-1000:] or "audio normalization failed")


def synthesize_storyboard(
    *,
    content_id: str,
    storyboard: dict[str, Any] | None,
    script: dict[str, Any] | None = None,
    audio_root: Path | None = None,
) -> dict[str, Any]:
    """Synthesize one audio track for all scenes and return the manifest needed by render."""
    provider = _provider()
    if provider == "none":
        raise TTSError("tts_provider_disabled", "TTS is disabled; set TTS_PROVIDER to a configured provider")
    if provider not in _PROVIDERS:
        raise TTSError("tts_provider_unsupported", f"unsupported TTS provider: {provider}")
    scenes = []
    if isinstance(storyboard, dict):
        scenes = storyboard.get("scenes") or []
    if not scenes and isinstance(script, dict):
        scenes = script.get("scenes") or []
    if not isinstance(scenes, list) or not scenes:
        raise TTSError("tts_no_scenes", "A storyboard or script with scenes is required", 422)
    root = audio_root or (Path(settings.RENDERS_DIR) / "audio")
    safe_id = "".join(ch for ch in str(content_id or "content") if ch.isalnum() or ch in "-_")[:64] or "content"
    workdir = root / f"{safe_id}-{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}"
    try:
        workdir.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        raise TTSError("tts_storage_unavailable", f"Cannot write TTS audio under {root}: {exc}", 503) from exc
    _fn, suffix = _PROVIDERS[provider]
    clips: list[Path] = []
    total = 0.0
    try:
        for index, scene in enumerate(scenes[:120]):
            if not isinstance(scene, dict):
                continue
            text = (
                scene.get("narration")
                or scene.get("subtitle")
                or scene.get("title")
                or ""
            )
            if not str(text).strip():
                continue
            try:
                duration = max(1.0, min(float(scene.get("dur") or scene.get("duration") or 5), 600.0))
            except (TypeError, ValueError):
                duration = 5.0
            raw = workdir / f"scene-{index:03d}.raw{suffix}"
            synthesize_text(str(text), raw)
            clip = workdir / f"scene-{index:03d}.wav"
            _normalize_clip(raw, clip, duration)
            clips.append(clip)
            total += duration
        if not clips:
            raise TTSError("tts_no_text", "No scene contained narration or subtitle text", 422)
        concat = workdir / "concat.txt"
        concat.write_text("".join(f"file '{clip.as_posix()}'\n" for clip in clips), encoding="utf-8")
        audio_path = workdir / "audio.wav"
        result = _run([
            "ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat),
            "-c", "copy", str(audio_path),
        ], timeout=300)
        if result.returncode != 0 or not audio_path.is_file() or audio_path.stat().st_size == 0:
            raise TTSError("tts_concat_failed", result.stderr[-1000:] or "audio concat failed")
        return {
            "ok": True,
            "audio_path": str(audio_path),
            "provider": provider,
            "voice": settings.TTS_VOICE,
            "duration_seconds": round(total, 3),
            "scene_count": len(clips),
            "tts_status": "synthesized",
        }
    except Exception:
        shutil.rmtree(workdir, ignore_errors=True)
        raise
