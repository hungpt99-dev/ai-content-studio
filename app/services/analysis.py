"""rea-video analysis pipeline for AI Content Studio.

The only external command ever run here is ``rea-video decompose`` (analysis).
``remake``, ``remake-plan``, ``remake-run``, ``capsule-draft``, ``plan`` and
``assemble`` are never invoked and their output is never read from a breakdown.

Safety properties:
* no shell: every subprocess call is an argv list with ``shell=False``;
* uploads and URL downloads are size-capped and ffprobe-validated before analysis;
* URLs are restricted to an explicit host allowlist (including redirects);
* local paths are never accepted from clients (uploads are written from bytes).
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

log = logging.getLogger("studio.style_analysis")

TOOL_NAME = "rea-video"
FORBIDDEN_SUBCOMMANDS = {
    "remake",
    "remake-plan",
    "remake-run",
    "capsule-draft",
    "capsule",
    "plan",
    "assemble",
    "code-remake",
    "drive",
}
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".ts"}
ALLOWED_MIME_PREFIXES = ("video/", "application/octet-stream", "application/mp4", "application/x-m4a", "audio/")
DEFAULT_ALLOWED_HOSTS = (
    "commondatastorage.googleapis.com,storage.googleapis.com,"
    "github.com,objects.githubusercontent.com,raw.githubusercontent.com,"
    "cdn.jsdelivr.net,archive.org"
)


class AnalysisError(Exception):
    """A expected, client-visible analysis failure."""

    def __init__(self, code: str, message: str, status_code: int = 422, details: dict | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


@dataclass(frozen=True)
class Source:
    path: Path
    filename: str
    kind: str  # upload|url
    url: str | None
    sha256: str
    size_bytes: int
    duration_seconds: float
    width: int | None
    height: int | None
    fps: float | None
    has_audio: bool
    vcodec: str | None
    acodec: str | None
    metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class AnalysisOptions:
    vlm: bool = False
    ocr_lang: str = "en"
    stems: bool = False
    asr: bool = False
    timeout_seconds: int = 900
    workers: int = 4
    cleanup: bool = True
    keep_failed: bool = False
    name: str | None = None
    project_id: str | None = None
    create_template: bool = True


# --------------------------------------------------------------------------- limits / config


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def max_upload_bytes() -> int:
    return max(1, _env_int("STYLE_ANALYSIS_MAX_BYTES", 1024 * 1024 * 1024))


def max_duration_seconds() -> float:
    return float(_env_int("STYLE_ANALYSIS_MAX_DURATION_SECONDS", 600))


def analysis_timeout_seconds() -> int:
    return max(30, _env_int("STYLE_ANALYSIS_TIMEOUT_SECONDS", 900))


def allowed_hosts() -> set[str]:
    raw = os.environ.get("STYLE_ANALYSIS_ALLOWED_HOSTS", DEFAULT_ALLOWED_HOSTS)
    hosts = {part.strip().lower().rstrip(".") for part in raw.split(",") if part.strip()}
    return hosts or set(DEFAULT_ALLOWED_HOSTS.split(","))


def work_root() -> Path:
    return Path(os.environ.get("STYLE_ANALYSIS_WORK_DIR", "/opt/ai-studio/data/style_analysis"))


# --------------------------------------------------------------------------- probing / validation


def _ffprobe_path() -> str:
    path = shutil.which("ffprobe")
    if not path:
        raise AnalysisError(
            "ffprobe_not_installed",
            "ffprobe is required to validate media but was not found on PATH",
            503,
        )
    return path


def probe_media(path: str | Path) -> dict[str, Any]:
    """ffprobe inspection. Raises AnalysisError for missing tool / no video / unknown duration."""
    path = Path(path)
    if not path.is_file():
        raise AnalysisError("source_unavailable", f"source file not found: {path}", 422)
    cmd = [
        _ffprobe_path(),
        "-v",
        "error",
        "-show_entries",
        "format=duration,size,format_name:stream=index,codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,duration",
        "-of",
        "json",
        str(path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30, shell=False)
    except subprocess.TimeoutExpired:
        raise AnalysisError("probe_timeout", "ffprobe timed out", 504) from None
    except OSError as exc:
        raise AnalysisError("probe_failed", f"ffprobe could not run: {exc}", 503) from None
    if proc.returncode != 0:
        raise AnalysisError("unsupported_media", "ffprobe could not read the media file", 422, {"stderr": proc.stderr[:1000]})
    try:
        data = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        raise AnalysisError("unsupported_media", "ffprobe returned invalid JSON", 422) from None
    streams = data.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise AnalysisError("unsupported_media", "the file has no video stream", 422)
    duration = _float((data.get("format") or {}).get("duration")) or _float(video.get("duration"))
    if duration is None or duration <= 0:
        raise AnalysisError("duration_unknown", "could not determine a positive duration", 422)
    size = _int((data.get("format") or {}).get("size")) or path.stat().st_size
    fps = _parse_fps(video.get("r_frame_rate") or video.get("avg_frame_rate"))
    return {
        "duration_seconds": round(duration, 3),
        "size_bytes": size,
        "width": _int(video.get("width")),
        "height": _int(video.get("height")),
        "fps": round(fps, 3) if fps else None,
        "vcodec": video.get("codec_name"),
        "acodec": next((s.get("codec_name") for s in streams if s.get("codec_type") == "audio"), None),
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "format_name": (data.get("format") or {}).get("format_name"),
    }


def _float(value: Any, default: float | None = None) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _int(value: Any, default: int | None = None) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_fps(value: Any) -> float | None:
    if not value:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value)
    if "/" in text:
        num, den = text.split("/", 1)
        try:
            den_f = float(den)
            return float(num) / den_f if den_f else None
        except ValueError:
            return None
    return _float(text)


def _safe_filename(filename: str | None, fallback: str = "source.mp4") -> str:
    name = (filename or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip() or fallback
    return name[:200]


def _check_size_and_duration(meta: dict, source_name: str) -> None:
    size = int(meta.get("size_bytes") or 0)
    if size <= 0:
        raise AnalysisError("empty_file", f"{source_name} is empty", 422)
    if size > max_upload_bytes():
        raise AnalysisError(
            "file_too_large",
            f"{source_name} is {size} bytes; the limit is {max_upload_bytes()} bytes",
            413,
        )
    duration = float(meta.get("duration_seconds") or 0)
    if duration > max_duration_seconds():
        raise AnalysisError(
            "duration_too_long",
            f"{source_name} is {duration:.1f}s; the limit is {max_duration_seconds():.0f}s",
            422,
        )


def _make_source(path: Path, filename: str, kind: str, url: str | None, meta: dict) -> Source:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return Source(
        path=path,
        filename=filename,
        kind=kind,
        url=url,
        sha256=digest.hexdigest(),
        size_bytes=int(meta.get("size_bytes") or path.stat().st_size),
        duration_seconds=float(meta.get("duration_seconds") or 0),
        width=meta.get("width"),
        height=meta.get("height"),
        fps=meta.get("fps"),
        has_audio=bool(meta.get("has_audio")),
        vcodec=meta.get("vcodec"),
        acodec=meta.get("acodec"),
        metadata=meta,
    )


def prepare_upload(data: bytes, filename: str, dest_dir: str | Path) -> Source:
    """Write uploaded bytes into ``dest_dir``, probe and validate them."""
    if not data:
        raise AnalysisError("empty_file", "upload is empty", 422)
    if len(data) > max_upload_bytes():
        raise AnalysisError(
            "file_too_large",
            f"upload is {len(data)} bytes; the limit is {max_upload_bytes()} bytes",
            413,
        )
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    safe = _safe_filename(filename)
    suffix = Path(safe).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise AnalysisError(
            "unsupported_format",
            f"unsupported file type '{suffix or 'none'}'; allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
            422,
        )
    path = dest_dir / f"source{suffix}"
    path.write_bytes(data)
    meta = probe_media(path)
    _check_size_and_duration(meta, safe)
    return _make_source(path, safe, "upload", None, meta)


def _allowed_mime(content_type: str) -> bool:
    content_type = (content_type or "").lower()
    return content_type.startswith(ALLOWED_MIME_PREFIXES) or content_type == "application/octet-stream"


class _AllowedRedirect(HTTPRedirectHandler):
    def __init__(self, hosts: set[str]) -> None:
        self.hosts = hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001 - urllib signature
        host = (urlparse(newurl).hostname or "").lower()
        if host not in self.hosts:
            raise AnalysisError(
                "host_not_allowed",
                f"redirect to host '{host}' is not allowed",
                422,
                {"host": host},
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download_url(url: str, dest_dir: str | Path) -> Source:
    """Download an allowlisted http(s) URL with a hard size cap and per-hop host checks."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise AnalysisError("unsupported_url_scheme", "only http(s) URLs are accepted", 422)
    if parsed.username or parsed.password:
        raise AnalysisError("invalid_url", "URLs with embedded credentials are not accepted", 422)
    host = (parsed.hostname or "").lower()
    if host not in allowed_hosts():
        raise AnalysisError(
            "host_not_allowed",
            f"host '{host}' is not in STYLE_ANALYSIS_ALLOWED_HOSTS",
            422,
            {"host": host, "allowed": sorted(allowed_hosts())},
        )
    suffix = Path(parsed.path).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        suffix = ".mp4"
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"source{suffix}"
    opener = build_opener(_AllowedRedirect(allowed_hosts()))
    request = Request(url, headers={"User-Agent": "ai-studio-style-analysis/1.0", "Accept": "*/*"})
    try:
        with opener.open(request, timeout=30) as response:
            content_type = (response.headers.get_content_type() or "").lower()
            if not _allowed_mime(content_type):
                raise AnalysisError(
                    "unsupported_media",
                    f"the URL did not return a video payload (Content-Type: {content_type or 'unknown'})",
                    422,
                )
            declared = response.headers.get("Content-Length")
            if declared and _int(declared) and _int(declared) > max_upload_bytes():
                raise AnalysisError("file_too_large", "the remote file exceeds the size limit", 413)
            total = 0
            with dest.open("wb") as fh:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > max_upload_bytes():
                        raise AnalysisError("file_too_large", "the remote file exceeds the size limit", 413)
                    fh.write(chunk)
    except AnalysisError:
        dest.unlink(missing_ok=True)
        raise
    except Exception as exc:  # noqa: BLE001 - network failures are client-visible errors
        dest.unlink(missing_ok=True)
        raise AnalysisError("download_failed", f"could not download URL: {exc}", 422) from None
    if not dest.is_file() or dest.stat().st_size == 0:
        raise AnalysisError("empty_file", "the downloaded URL was empty", 422)
    meta = probe_media(dest)
    _check_size_and_duration(meta, parsed.path or url)
    return _make_source(dest, _safe_filename(Path(parsed.path).name or "source.mp4"), "url", url, meta)


def prepare_source(*, file_path: str | None = None, url: str | None = None, filename: str | None = None, dest_dir: str | Path) -> Source:
    """Validate an upload or URL into ``dest_dir`` and return its Source."""
    if file_path and url:
        raise AnalysisError("multiple_sources", "provide either a local file or a URL, not both", 422)
    if not file_path and not url:
        raise AnalysisError("source_required", "provide a file upload or an allowlisted URL", 422)
    if file_path:
        path = Path(file_path)
        if not path.is_file():
            raise AnalysisError("source_unavailable", "local source file was not found", 422)
        meta = probe_media(path)
        _check_size_and_duration(meta, path.name)
        return _make_source(path, _safe_filename(path.name), "upload", None, meta)
    return download_url(url, dest_dir)


# --------------------------------------------------------------------------- rea-video execution


def resolve_rea_video_prefix() -> list[str]:
    explicit = os.environ.get("STYLE_ANALYSIS_REA_VIDEO_BIN") or os.environ.get("REA_VIDEO_BIN")
    if explicit:
        path = Path(explicit).expanduser()
        if not path.exists():
            raise AnalysisError(
                "rea_video_not_installed",
                f"rea-video executable not found: {explicit}",
                503,
            )
        return [str(path)]
    found = shutil.which("rea-video")
    if found:
        return [found]
    return [sys.executable, "-m", "rea_video"]


def check_rea_video() -> dict[str, Any]:
    """Preflight: rea-video must exist and answer --help. Never runs analysis."""
    prefix = resolve_rea_video_prefix()
    try:
        proc = subprocess.run(
            [*prefix, "decompose", "--help"],
            capture_output=True,
            text=True,
            timeout=30,
            shell=False,
        )
    except FileNotFoundError:
        raise AnalysisError("rea_video_not_installed", "rea-video executable was not found", 503) from None
    except subprocess.TimeoutExpired:
        raise AnalysisError("rea_video_not_installed", "rea-video did not start within 30s", 503) from None
    if proc.returncode != 0:
        raise AnalysisError(
            "rea_video_not_installed",
            "rea-video is installed but not runnable",
            503,
            {"stderr": (proc.stderr or "")[:1000]},
        )
    return {"available": True, "prefix": prefix}


def _warnings_from_stderr(stderr: str) -> list[str]:
    warnings: list[str] = []
    lowered = stderr.lower()
    if "no module named 'rapidocr'" in lowered or 'no module named "rapidocr"' in lowered:
        warnings.append("ocr_unavailable")
    if "no module named 'onnxruntime'" in lowered or "onnxruntime" in lowered and "not installed" in lowered:
        warnings.append("stems_unavailable")
    if "sherpa-onnx" in lowered or "no module named 'sherpa'" in lowered:
        warnings.append("asr_unavailable")
    if "traceback (most recent call last)" in lowered:
        warnings.append("stderr_traceback")
    return warnings


def run_rea_video(
    source: Source,
    workdir: Path,
    options: AnalysisOptions,
    *,
    diagnostics: dict | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run ``rea-video decompose`` only. Returns (breakdown, diagnostics)."""
    workdir.mkdir(parents=True, exist_ok=True)
    outdir = workdir / "rea-output"
    outdir.mkdir(parents=True, exist_ok=True)
    prefix = resolve_rea_video_prefix()
    cmd = [
        *prefix,
        "decompose",
        str(source.path),
        "-o",
        str(outdir),
        "--lang",
        "en",
    ]
    if not options.vlm:
        cmd.append("--no-vlm")
    if not options.stems:
        cmd.append("--no-stems")
    if not options.asr:
        cmd.append("--no-asr")
    cmd += ["--ocr-lang", options.ocr_lang if options.ocr_lang in {"zh", "en", "ja", "ko"} else "en"]
    cmd += ["--workers", str(max(1, options.workers))]
    if any(part in FORBIDDEN_SUBCOMMANDS for part in cmd[1:]):
        # Defensive: this module must never plan or remake, even if options are misread.
        raise AnalysisError("internal_violation", "refused to run a non-analysis rea-video subcommand", 500)

    started = time.time()
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(workdir),
            capture_output=True,
            text=True,
            timeout=options.timeout_seconds,
            shell=False,
            env=env,
        )
    except subprocess.TimeoutExpired:
        raise AnalysisError(
            "analysis_timeout",
            f"rea-video exceeded the {options.timeout_seconds}s timeout",
            504,
        ) from None
    except FileNotFoundError:
        raise AnalysisError("rea_video_not_installed", "rea-video executable was not found", 503) from None
    except OSError as exc:
        raise AnalysisError("rea_video_failed", f"could not execute rea-video: {exc}", 503) from None

    elapsed = round(time.time() - started, 1)
    breakdown_path = outdir / "breakdown.json"
    if proc.returncode != 0 or not breakdown_path.is_file():
        stderr_tail = (proc.stderr or "")[-2000:]
        code = "analysis_failed"
        if proc.returncode == 124:
            code = "analysis_timeout"
        raise AnalysisError(
            code,
            f"rea-video exited with code {proc.returncode} and produced no usable breakdown",
            500,
            {"exit_code": proc.returncode, "stderr_tail": stderr_tail},
        )
    try:
        breakdown = json.loads(breakdown_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise AnalysisError("output_invalid", f"could not read breakdown.json: {exc}", 500) from None
    if not isinstance(breakdown, dict) or breakdown.get("tool", {}).get("name") != TOOL_NAME:
        raise AnalysisError("output_invalid", "breakdown.json is not a rea-video result", 500)

    stderr = proc.stderr or ""
    warnings = _warnings_from_stderr(stderr)
    pack = breakdown.get("packaging") or {}
    ocr_info = pack.get("ocr") or {}
    ocr_ran = bool(_int(ocr_info.get("frames")) or (pack.get("text_cues") or []))
    stems_info = breakdown.get("stems") or {}
    asr_info = breakdown.get("speech") or {}
    vlm_info = (breakdown.get("analysis") or {}).get("vlm") or {}
    models = {
        "ocr": {
            "requested": True,
            "available": "ocr_unavailable" not in warnings,
            "ran": ocr_ran,
            "frames": _int(ocr_info.get("frames")) or 0,
        },
        "stems": {
            "requested": options.stems,
            "ran": bool(stems_info.get("ok")) if stems_info else False,
            "available": None if not options.stems else ("stems_unavailable" not in warnings),
        },
        "asr": {
            "requested": options.asr,
            "ran": bool(asr_info.get("ok")) if asr_info else False,
            "available": None if not options.asr else ("asr_unavailable" not in warnings),
        },
        "vlm": {"requested": options.vlm, "used": bool(vlm_info.get("used"))},
    }
    if options.ocr_lang and not ocr_ran:
        warnings.append("ocr_no_text_or_unavailable")
    diagnostics = {
        "engine": TOOL_NAME,
        "engine_version": (breakdown.get("tool") or {}).get("version"),
        "command": cmd,
        "exit_code": proc.returncode,
        "duration_seconds": elapsed,
        "stderr_tail": stderr[-2000:],
        "warnings": warnings,
        "models": models,
        "options": {
            "vlm": options.vlm,
            "ocr_lang": options.ocr_lang,
            "stems": options.stems,
            "asr": options.asr,
            "timeout_seconds": options.timeout_seconds,
            "workers": options.workers,
        },
        **(diagnostics or {}),
    }
    return breakdown, diagnostics


# --------------------------------------------------------------------------- normalization


def _unknown(
    code: str,
    category: str,
    severity: str,
    question: str,
    evidence: dict | None = None,
    affects: str = "template",
) -> dict[str, Any]:
    return {
        "code": code,
        "category": category,
        "severity": severity,
        "question": question,
        "evidence": evidence or {},
        "affects": affects,
        "status": "open",
    }


def _compact_audio(value: Any, limit: int = 80) -> Any:
    if not isinstance(value, dict):
        return value
    out: dict[str, Any] = {}
    for key, item in value.items():
        if isinstance(item, list):
            out[key] = item[:limit]
        elif isinstance(item, dict):
            out[key] = _compact_audio(item, limit)
        else:
            out[key] = item
    return out


def _audio_style(breakdown: dict, source: Source) -> dict[str, Any]:
    audio = breakdown.get("audio") or {}
    speech = breakdown.get("speech") or {}
    dialogue = [
        {
            "start": _float(line.get("start")) or 0.0,
            "end": _float(line.get("end")) or 0.0,
            "text": line.get("text") or "",
        }
        for line in (speech.get("lines") or [])
        if isinstance(line, dict) and (line.get("text") or "").strip()
    ][:200]
    return {
        "has_audio": bool(audio.get("has_audio", source.has_audio)),
        "voice": _compact_audio(audio.get("voice")),
        "music": _compact_audio(audio.get("music")),
        "sfx": _compact_audio(audio.get("sfx")),
        "tempo_bpm": audio.get("tempo_bpm"),
        "beat_synced_edit": bool(audio.get("beat_synced_edit")),
        "speech_likely": bool(audio.get("speech_likely")),
        "music_likely": bool(audio.get("music_likely")),
        "dialogue": dialogue,
        "stems": breakdown.get("stems") or {},
        "note": "Audio style comes from rea-video's analysis of the mixed track; stems/ASR are optional.",
    }


def _caption_text(cue: dict) -> str:
    lines = cue.get("lines")
    if isinstance(lines, list) and any(str(x).strip() for x in lines):
        return " ".join(str(x).strip() for x in lines if str(x).strip())
    return str(cue.get("text") or "").strip()


def _captions_for_shot(shot: dict, packaging: dict) -> list[dict[str, Any]]:
    shot_id = shot.get("id")
    index = shot.get("index")
    cues: list[dict[str, Any]] = []
    seen: set[tuple[float, float, str]] = set()

    def add(cue: dict, fallback_kind: str | None = None) -> None:
        try:
            start = round(float(cue.get("t0")), 3)
            end = round(float(cue.get("t1")), 3)
        except (TypeError, ValueError):
            return
        text = _caption_text(cue)
        if not text or end <= start:
            return
        key = (start, end, text)
        if key in seen:
            return
        seen.add(key)
        cues.append(
            {
                "start": start,
                "end": end,
                "text": text,
                "kind": cue.get("kind") or fallback_kind or "text",
                "confidence": cue.get("conf"),
                "bbox": cue.get("bbox"),
                "line_h": cue.get("line_h"),
                "angle": cue.get("angle"),
                "style": cue.get("style") or {},
                "part_of_picture": bool(cue.get("part_of_picture")),
                "samples": cue.get("samples"),
            }
        )

    for cue in packaging.get("text_cues") or []:
        if not isinstance(cue, dict):
            continue
        shot_ref = cue.get("shot")
        if shot_ref is not None and shot_ref not in (None, index, str(index), shot_id):
            continue
        if cue.get("part_of_picture"):
            # Words baked into a rendered picture are still captions in a style template, but flagged.
            pass
        add(cue, "text")
    for track in (shot.get("text") or {}).get("tracks") or []:
        if not isinstance(track, dict):
            continue
        for cue in track.get("cues") or track.get("lines") or []:
            if isinstance(cue, dict):
                add(cue, "text")
    cues.sort(key=lambda c: (c["start"], c["end"]))
    return cues


def _settings_for_shot(shot: dict, source: Source) -> dict[str, Any]:
    features = shot.get("features") or {}
    base = shot.get("base") or {}
    motion = shot.get("motion") or {}
    beats = []
    for beat in shot.get("beats") or []:
        value = _float(beat)
        if value is not None and 0 <= value <= float(shot.get("duration") or 0):
            beats.append(round(value, 3))
    keyframes = [
        {"t": _float(k.get("t")) or 0.0, "role": k.get("role") or "key"}
        for k in (shot.get("keyframes") or [])
        if isinstance(k, dict)
    ][:48]
    material = shot.get("material") or {}
    return {
        "method": base.get("label"),
        "method_label_zh": base.get("label_zh"),
        "confidence": base.get("confidence"),
        "decided_by": base.get("decided_by"),
        "camera": features.get("camera") or "unknown",
        "motion_regime": features.get("motion_regime") or "unknown",
        "motion_events": len(motion.get("events") or []),
        "measured": {
            "dup_ratio": features.get("dup_ratio"),
            "motion_pairs": features.get("motion_pairs"),
            "luma": features.get("luma"),
            "saturation": features.get("saturation"),
            "contrast": features.get("contrast"),
            "sharp_period": features.get("sharp_period"),
            "zero_pixel_ratio": features.get("zero_pixel_ratio"),
        },
        "beats": beats,
        "keyframes": keyframes,
        "transition_in": shot.get("transition_in"),
        "text_coverage": (shot.get("text") or {}).get("text_coverage"),
        "has_real_material": bool(material.get("items")),
        "source": {
            "width": source.width,
            "height": source.height,
            "fps": source.fps,
            "has_audio": source.has_audio,
        },
    }


def _prompt_for_shot(shot: dict, captions: list[dict], settings: dict) -> dict[str, Any]:
    method = settings.get("method") or "unknown"
    duration = _float(shot.get("duration")) or 0.0
    bits = [f"{method} shot, {duration:.1f}s", f"camera: {settings.get('camera')}", f"motion: {settings.get('motion_regime')}"]
    measured = settings.get("measured") or {}
    if measured.get("luma") is not None:
        bits.append(f"luma {measured['luma']}, saturation {measured.get('saturation')}")
    if captions:
        bits.append("on-screen text: " + " | ".join(c["text"] for c in captions))
    if settings.get("beats"):
        bits.append("beat markers: " + ", ".join(str(b) for b in settings["beats"][:12]))
    prompt = "Recreate this shot from the analysis: " + "; ".join(bits) + "."
    return {
        "prompt": prompt,
        "template": "shot_recreation_v1",
        "source": "reconstructed_from_analysis",
        "verified_by_vlm": bool((shot.get("vlm") or {}).get("used")),
        "confidence": settings.get("confidence"),
        "variables": {
            "shot_index": shot.get("index"),
            "start_seconds": _float(shot.get("start")) or 0.0,
            "end_seconds": _float(shot.get("end")) or 0.0,
            "duration_seconds": duration,
            "method": method,
            "camera": settings.get("camera"),
            "motion": settings.get("motion_regime"),
            "text": " ".join(c["text"] for c in captions),
            "beats": settings.get("beats") or [],
        },
    }


def _required_inputs_for_shot(shot: dict) -> list[dict[str, Any]]:
    inputs: list[dict[str, Any]] = [
        {"id": "source_video", "type": "video", "required": True, "reason": "the analyzed source video"}
    ]
    material = shot.get("material") or {}
    for idx, item in enumerate(material.get("items") or []):
        if not isinstance(item, dict):
            continue
        inputs.append(
            {
                "id": str(item.get("id") or f"material_{idx + 1}"),
                "type": item.get("kind") or "asset",
                "required": True,
                "reason": "real material used in this shot",
                "reference": item.get("reference"),
            }
        )
    for idx, asset in enumerate(shot.get("embedded_assets") or []):
        if isinstance(asset, dict):
            inputs.append(
                {
                    "id": str(asset.get("id") or f"embedded_{idx + 1}"),
                    "type": asset.get("kind") or "embedded_asset",
                    "required": True,
                    "reason": "embedded asset detected in the shot",
                }
            )
    return inputs


def _constraints_for_shot(shot: dict, source: Source, captions: list[dict]) -> list[dict[str, Any]]:
    duration = _float(shot.get("duration")) or 0.0
    return [
        {"id": "duration", "description": "Match the measured shot duration", "value": round(duration, 3), "tolerance_seconds": 0.1},
        {"id": "aspect", "description": "Match the source aspect ratio", "value": _aspect(source.width, source.height)},
        {"id": "fps", "description": "Match the source frame rate", "value": source.fps},
        {"id": "captions", "description": "Preserve on-screen caption text and timing", "value": bool(captions)},
        {"id": "rights", "description": "Analysis does not verify licensing or usage rights", "value": "unverified"},
    ]


def _aspect(width: int | None, height: int | None) -> str | None:
    if not width or not height:
        return None
    from math import gcd

    divisor = gcd(int(width), int(height))
    return f"{int(width) // divisor}:{int(height) // divisor}"


def normalize_breakdown(
    breakdown: dict[str, Any],
    source: Source,
    options: AnalysisOptions,
    diagnostics: dict[str, Any],
    *,
    name: str | None = None,
) -> dict[str, Any]:
    """Convert a rea-video breakdown into the style-template spec (analysis fields only)."""
    shots_in = breakdown.get("shots") or []
    if not shots_in:
        raise AnalysisError("output_invalid", "rea-video returned no shots", 500)
    summary = breakdown.get("summary") or {}
    packaging = breakdown.get("packaging") or {}
    audio_style = _audio_style(breakdown, source)
    warnings = list(diagnostics.get("warnings") or [])

    shots: list[dict[str, Any]] = []
    unknowns: dict[str, dict[str, Any]] = {}

    def add_unknown(item: dict[str, Any]) -> None:
        unknowns.setdefault(item["code"], item)

    for shot in shots_in:
        if not isinstance(shot, dict):
            continue
        captions = _captions_for_shot(shot, packaging)
        settings = _settings_for_shot(shot, source)
        prompts = _prompt_for_shot(shot, captions, settings)
        shot_unknowns: list[dict[str, Any]] = []
        confidence = _float(settings.get("confidence")) or 0.0
        if confidence < 0.7:
            item = _unknown(
                f"low_confidence_method:{shot.get('index')}",
                "analysis",
                "medium",
                f"Shot {shot.get('index')} method confidence is {confidence:.2f}; verify the production method before relying on it.",
                {"shot_id": shot.get("id"), "confidence": confidence, "decided_by": settings.get("decided_by")},
                f"shot:{shot.get('index')}",
            )
            shot_unknowns.append(item)
            add_unknown(item)
        shots.append(
            {
                "index": shot.get("index"),
                "id": shot.get("id"),
                "start": _float(shot.get("start")) or 0.0,
                "end": _float(shot.get("end")) or 0.0,
                "duration": _float(shot.get("duration")) or 0.0,
                "label": settings.get("method"),
                "method": settings.get("method"),
                "confidence": settings.get("confidence"),
                "settings": settings,
                "captions": captions,
                "prompts": prompts,
                "required_inputs": _required_inputs_for_shot(shot),
                "constraints": _constraints_for_shot(shot, source, captions),
                "unknowns": [item["code"] for item in shot_unknowns],
            }
        )

    vlm_used = bool(((breakdown.get("analysis") or {}).get("vlm") or {}).get("used"))
    if not vlm_used:
        add_unknown(
            _unknown(
                "no_vlm_visual_verification",
                "model",
                "medium",
                "No vision model confirmed the live-action/AI/3D/code-render call for each shot; labels come from deterministic pixel evidence.",
                {"vlm": (breakdown.get("analysis") or {}).get("vlm")},
            )
        )
    ocr_info = (packaging.get("ocr") or {})
    ocr_ran = bool(_int(ocr_info.get("frames")) or (packaging.get("text_cues") or []))
    if not ocr_ran:
        add_unknown(
            _unknown(
                "text_ocr_unavailable_or_no_text",
                "text",
                "high" if "ocr_unavailable" in warnings else "medium",
                "On-screen text/captions could not be read (OCR unavailable or no text detected). Captions may be incomplete.",
                {"ocr": ocr_info, "warnings": warnings},
            )
        )
    audio_present = bool(audio_style.get("has_audio"))
    if audio_present and not (breakdown.get("stems") or {}).get("ok"):
        add_unknown(
            _unknown(
                "audio_separation_not_run",
                "audio",
                "medium",
                "Music/voice separation and speaker labels were not run; audio style is from the mixed track.",
                {"stems": breakdown.get("stems") or {}},
            )
        )
    if audio_present and not (breakdown.get("speech") or {}).get("ok"):
        add_unknown(
            _unknown(
                "dialogue_transcript_not_run",
                "audio",
                "low",
                "Speech transcription was not run, so spoken dialogue is not in the spec; captions cover on-screen text only.",
                {"speech": (breakdown.get("speech") or {})},
            )
        )
    add_unknown(
        _unknown(
            "prompts_reconstructed",
            "methodology",
            "medium",
            "Prompts are reconstruction hints derived from analysis, not verified generation prompts and not a remake plan.",
            {"prompts_source": "reconstructed_from_analysis"},
        )
    )
    add_unknown(
        _unknown(
            "rights_not_verified",
            "legal",
            "high",
            "Ownership/licensing of the source and any recreated assets is not verified by analysis.",
            {"source_sha256": source.sha256},
        )
    )
    if diagnostics.get("engine_version") is None:
        add_unknown(
            _unknown(
                "engine_version_unknown",
                "tool",
                "low",
                "The rea-video engine version was not reported by the analysis output.",
            )
        )
    for warning in warnings:
        if warning in {"ocr_unavailable", "stems_unavailable", "asr_unavailable", "stderr_traceback"} and warning not in {
            item["code"] for item in unknowns.values()
        }:
            add_unknown(
                _unknown(
                    f"tool_{warning}",
                    "tool",
                    "medium",
                    f"rea-video reported a tool warning: {warning}.",
                    {"warning": warning},
                )
            )

    source_meta = {
        "kind": source.kind,
        "filename": source.filename,
        "url": source.url,
        "sha256": source.sha256,
        "size_bytes": source.size_bytes,
        "duration_seconds": source.duration_seconds,
        "width": source.width,
        "height": source.height,
        "fps": source.fps,
        "has_audio": source.has_audio,
        "vcodec": source.vcodec,
        "acodec": source.acodec,
    }
    all_unknowns = list(unknowns.values())
    spec = {
        "schema": "ai-studio.style_template.v1",
        "name": (name or Path(source.filename).stem or "style template")[:160],
        "kind": "video",
        "version": "1.0.0",
        "source": source_meta,
        "analysis": {
            "engine": TOOL_NAME,
            "engine_version": diagnostics.get("engine_version"),
            "verdict": summary.get("verdict"),
            "confidence": summary.get("confidence"),
            "shot_count": len(shots),
            "vlm_used": vlm_used,
            "ocr_ran": ocr_ran,
            "stems_ran": bool((breakdown.get("stems") or {}).get("ok")),
            "asr_ran": bool((breakdown.get("speech") or {}).get("ok")),
            "warnings": warnings,
            "models": diagnostics.get("models") or {},
        },
        "global_style": {
            "aspect_ratio": _aspect(source.width, source.height),
            "fps": source.fps,
            "duration_seconds": source.duration_seconds,
            "production_mix": summary.get("production_mix") or [],
            "audio": audio_style,
        },
        "shots": shots,
        "audio_style": audio_style,
        "prompts": {
            "template": "style_template_v1",
            "global_prompt": (
                "Recreate the analyzed style. Follow the per-shot method, camera/motion, on-screen text, "
                "timing and audio style; preserve the source aspect ratio and shot durations. "
                "Prompts are reconstruction hints, not a generation guarantee."
            ),
            "variables": [
                "source_video",
                "shot_index",
                "start_seconds",
                "end_seconds",
                "duration_seconds",
                "method",
                "camera",
                "motion",
                "text",
                "beats",
            ],
        },
        "required_inputs": ["source_video"],
        "constraints": [
            {"id": "source_sha256", "description": "Derived from this exact source file", "value": source.sha256},
            {"id": "rights", "description": "Analysis does not verify licensing or usage rights", "value": "unverified"},
        ],
        "unknowns": all_unknowns,
        "summary": {
            "shot_count": len(shots),
            "caption_count": sum(len(shot["captions"]) for shot in shots),
            "unknown_count": len(all_unknowns),
            "degraded": bool(warnings) or not vlm_used or not ocr_ran,
        },
        "diagnostics": {
            "engine": TOOL_NAME,
            "engine_version": diagnostics.get("engine_version"),
            "duration_seconds": diagnostics.get("duration_seconds"),
            "warnings": warnings,
            "models": diagnostics.get("models") or {},
        },
    }
    return spec


# --------------------------------------------------------------------------- persistence helpers


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def analyze_file(source: Source, options: AnalysisOptions, workdir: Path, *, name: str | None = None) -> dict[str, Any]:
    """Run analysis and return the normalized spec plus diagnostics. Does not touch the DB."""
    breakdown, diagnostics = run_rea_video(source, workdir, options)
    spec = normalize_breakdown(breakdown, source, options, diagnostics, name=name)
    spec["diagnostics"]["workdir"] = str(workdir)
    spec["diagnostics"]["breakdown_seconds"] = (breakdown.get("analysis") or {}).get("seconds")
    return {"spec": spec, "diagnostics": diagnostics, "breakdown": breakdown}