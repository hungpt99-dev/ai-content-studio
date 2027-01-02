"""Style-template analysis tests: fixture normalization, safety, persistence, worker states.

Run with: python -m unittest discover -s tests -v
No pytest/httpx required: the router functions are exercised directly (upload objects
and sessions) and the app's own SQLite engine is patched for the test run.
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

FIXTURES = Path(__file__).resolve().parent / "fixtures"
BREAKDOWN_FIXTURE = FIXTURES / "rea_breakdown.json"
FAKE_BIN = FIXTURES / "fake_rea_video.py"
FAKE_FAIL_BIN = Path(tempfile.gettempdir()) / "fake_rea_video_fail.py"
FAKE_FAIL_BIN.write_text(
    "#!/usr/bin/env python3\nimport sys\nprint('boom', file=sys.stderr)\nraise SystemExit(3)\n",
    encoding="utf-8",
)
FAKE_FAIL_BIN.chmod(0o755)
FAKE_BIN.chmod(0o755)


class StyleAnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="style-tests-"))
        cls.video = cls.tmp / "clip.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-v", "error",
                "-f", "lavfi", "-i", "color=c=blue:s=320x240:d=4:r=10",
                "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                "-shortest", str(cls.video),
            ],
            check=True,
            capture_output=True,
        )
        cls.video_bytes = cls.video.read_bytes()

        os.environ["STUDIO_SECRET_KEY"] = "k" * 40
        os.environ["STUDIO_ENCRYPTION_KEY"] = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
        # app.db creates its engine at import; point it at an unreachable Postgres so no
        # SQLite pragma listener/pool settings interfere, and use a dedicated SQLite
        # engine/session below for all test persistence.
        os.environ["DATABASE_URL"] = "postgresql+psycopg://test:test@127.0.0.1:1/test"
        os.environ["STYLE_ANALYSIS_WORK_DIR"] = str(cls.tmp / "work")
        os.environ["STYLE_ANALYSIS_REA_VIDEO_BIN"] = str(FAKE_BIN)
        os.environ["FIXTURE_BREAKDOWN"] = str(BREAKDOWN_FIXTURE)
        os.environ["FIXTURE_ARGV"] = str(cls.tmp / "argv.json")
        os.environ["STYLE_ANALYSIS_ALLOWED_HOSTS"] = "127.0.0.1"

        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from app.models import Base

        cls.engine = create_engine(f"sqlite:///{cls.tmp / 'test.db'}")
        cls.SessionLocal = sessionmaker(bind=cls.engine, autoflush=False, autocommit=False, expire_on_commit=False)
        Base.metadata.create_all(bind=cls.engine)

        from app.routers import style_templates as router_module

        router_module.SessionLocal = cls.SessionLocal
        cls.router = router_module
        from app.services import analysis as analysis_service

        cls.analysis = analysis_service

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self) -> None:
        self.work = Path(tempfile.mkdtemp(dir=self.tmp, prefix="run-"))
        os.environ["STYLE_ANALYSIS_WORK_DIR"] = str(self.work)
        os.environ["FIXTURE_ARGV"] = str(self.work / "argv.json")
        self._orig_bin = os.environ.get("STYLE_ANALYSIS_REA_VIDEO_BIN")
        os.environ["STYLE_ANALYSIS_REA_VIDEO_BIN"] = str(FAKE_BIN)

    def tearDown(self) -> None:
        if self._orig_bin is None:
            os.environ.pop("STYLE_ANALYSIS_REA_VIDEO_BIN", None)
        else:
            os.environ["STYLE_ANALYSIS_REA_VIDEO_BIN"] = self._orig_bin
        shutil.rmtree(self.work, ignore_errors=True)

    # ---------------------------------------------------------------- helpers
    def _user(self, org):
        from app.models import User

        return User(org_id=org.id, email=f"u-{uuid4_hex()}@example.com", password_hash="x",
                    display_name="Tester", global_role="owner", is_active=True)

    def _org(self):
        from app.models import Org, Project

        org = Org(name="Test Org", slug=f"org-{uuid4_hex()}")
        project = Project(name="Test Project", slug=f"proj-{uuid4_hex()}", org_id=None)
        with self.SessionLocal() as s:
            s.add(org)
            s.flush()
            project.org_id = org.id
            s.add(project)
            s.commit()
            return org, project

    def _upload(self, data: bytes | None = None, filename: str = "clip.mp4"):
        from starlette.datastructures import Headers, UploadFile

        return UploadFile(
            file=io.BytesIO(self.video_bytes if data is None else data),
            filename=filename,
            headers=Headers({"content-type": "video/mp4"}),
        )

    def _create(self, *, file=None, url=None, create_template=True, user=None, org=None, project=None):
        from app.models import StyleAnalysis

        if user is None:
            org, project = self._org() if org is None else (org, project)
            user = self._user(org)
        if project is None and org is not None:
            from app.models import Project

            project = Project(name="P", slug=f"p-{uuid4_hex()}", org_id=org.id)
            with self.SessionLocal() as s:
                s.add(project)
                s.commit()
        opts = dict(
            file=file,
            url=url,
            name="Test template",
            project_id=str(project.id) if project else None,
            create_template=create_template,
            vlm=False,
            ocr_lang="en",
            stems=False,
            asr=False,
            timeout_seconds=300,
            workers=2,
            user=user,
            db=self.SessionLocal(),
        )
        try:
            return asyncio.run(self.router.create_analysis(**opts))
        finally:
            opts["db"].close()

    def _wait(self, analysis_id: str, statuses=("succeeded", "failed", "unavailable"), timeout: float = 20):
        import uuid as uuid_module

        from app.models import StyleAnalysis

        uid = uuid_module.UUID(analysis_id)
        deadline = time.time() + timeout
        while time.time() < deadline:
            # A short-lived read transaction per poll: a long-lived reader would hold
            # SQLite's shared lock and block the worker's commit.
            with self.SessionLocal() as s:
                row = s.get(StyleAnalysis, uid)
                if row is None:
                    raise AssertionError(f"analysis {analysis_id} disappeared")
                if row.status in statuses:
                    with self.SessionLocal() as s2:
                        return s2.get(StyleAnalysis, uid)
            time.sleep(0.1)
        raise AssertionError(f"analysis {analysis_id} did not finish")

    # ---------------------------------------------------------------- normalization
    def test_normalize_fixture_has_shots_captions_audio_prompts_constraints_unknowns(self):
        from app.services.analysis import AnalysisOptions, normalize_breakdown, prepare_source

        source = prepare_source(file_path=str(self.video), dest_dir=self.work)
        breakdown = json.loads(BREAKDOWN_FIXTURE.read_text(encoding="utf-8"))
        diagnostics = {
            "engine_version": "0.1.0",
            "warnings": [],
            "models": {"ocr": {"ran": True}, "stems": {"ran": True}, "asr": {"ran": True}},
            "duration_seconds": 12.0,
        }
        spec = normalize_breakdown(breakdown, source, AnalysisOptions(), diagnostics, name="Fixture style")

        self.assertEqual(spec["schema"], "ai-studio.style_template.v1")
        self.assertEqual(spec["version"], "1.0.0")
        self.assertEqual(spec["analysis"]["engine"], "rea-video")
        self.assertEqual(spec["analysis"]["engine_version"], "0.1.0")
        self.assertEqual(len(spec["shots"]), 2)
        self.assertEqual([shot["index"] for shot in spec["shots"]], [1, 2])
        self.assertEqual(spec["summary"]["caption_count"], 2)
        self.assertEqual(spec["shots"][0]["captions"][0]["text"], "HELLO")
        self.assertEqual(spec["shots"][1]["captions"][0]["text"], "WELCOME")
        self.assertEqual(spec["shots"][0]["captions"][0]["start"], 0.2)
        self.assertEqual(spec["shots"][0]["captions"][0]["end"], 1.8)
        self.assertTrue(spec["shots"][0]["prompts"]["variables"]["text"].startswith("HELLO"))
        self.assertEqual(spec["shots"][0]["prompts"]["variables"]["shot_index"], 1)
        self.assertEqual(spec["shots"][0]["prompts"]["template"], "shot_recreation_v1")
        self.assertEqual(spec["shots"][0]["settings"]["beats"], [1.0])
        self.assertEqual(spec["shots"][0]["constraints"][0]["value"], 2.0)
        self.assertTrue(spec["shots"][0]["constraints"][3]["value"])
        self.assertTrue(spec["shots"][1]["constraints"][3]["value"])
        self.assertIn("source_video", {item["id"] for item in spec["shots"][0]["required_inputs"]})
        self.assertIn("broll_01", {item["id"] for item in spec["shots"][1]["required_inputs"]})
        self.assertEqual(spec["audio_style"]["tempo_bpm"], 120)
        self.assertEqual(spec["audio_style"]["dialogue"][0]["text"], "hello there")
        self.assertTrue(spec["audio_style"]["stems"]["ok"])
        codes = {unknown["code"] for unknown in spec["unknowns"]}
        self.assertIn("low_confidence_method:2", codes)
        self.assertIn("prompts_reconstructed", codes)
        self.assertIn("rights_not_verified", codes)
        self.assertNotIn("no_vlm_visual_verification", codes)
        self.assertFalse(spec["summary"]["degraded"])
        self.assertEqual(spec["summary"]["unknown_count"], 3)

        # analysis-only: no plan/remake/narrative sections leak into the spec
        forbidden = {"production_plan", "shooting_plan", "narrative", "intent", "audio_plan", "replication", "remake"}

        def walk(value):
            if isinstance(value, dict):
                for key, item in value.items():
                    assert key not in forbidden, f"forbidden spec key leaked: {key}"
                    walk(item)
            elif isinstance(value, list):
                for item in value:
                    walk(item)

        walk(spec)

    def test_normalize_real_sample_shape(self):
        """The actual 80s sample: one code_render shot; OCR finds 140 text cues, no audio."""
        sample = Path("/opt/top5-render/renders/58eaf6d4-8db1-45d6-9264-eeb8e54e6a42-1798597449368/video.mp4")
        ocr_breakdown = Path("/root/.hermes/cache/scratch/rea-out-sample-ocr2/breakdown.json")
        plain_breakdown = Path("/root/.hermes/cache/scratch/rea-out-sample/breakdown.json")
        if ocr_breakdown.is_file():
            breakdown_path, expect_ocr = ocr_breakdown, True
        elif plain_breakdown.is_file():
            breakdown_path, expect_ocr = plain_breakdown, False
        else:
            self.skipTest("real sample/breakdown not available")
        if not sample.is_file():
            self.skipTest("real sample video not available")
        from app.services.analysis import AnalysisOptions, normalize_breakdown, prepare_source

        source = prepare_source(file_path=str(sample), dest_dir=self.work)
        breakdown = json.loads(breakdown_path.read_text(encoding="utf-8"))
        spec = normalize_breakdown(
            breakdown,
            source,
            AnalysisOptions(),
            {"engine_version": "0.1.0", "warnings": [], "models": {}, "duration_seconds": 153.6},
        )
        self.assertEqual(len(spec["shots"]), 1)
        self.assertEqual(spec["shots"][0]["label"], "code_render")
        self.assertAlmostEqual(spec["shots"][0]["confidence"], 0.911, places=3)
        self.assertEqual(spec["shots"][0]["start"], 0.0)
        self.assertEqual(spec["shots"][0]["end"], 80.0)
        if expect_ocr:
            self.assertEqual(spec["summary"]["caption_count"], 140)
            kinds = {c["kind"] for c in spec["shots"][0]["captions"]}
            self.assertIn("subtitle", kinds)
            self.assertNotIn("text_ocr_unavailable_or_no_text", {u["code"] for u in spec["unknowns"]})
        else:
            self.assertEqual(spec["summary"]["caption_count"], 0)
            self.assertIn("text_ocr_unavailable_or_no_text", {u["code"] for u in spec["unknowns"]})
        self.assertIn("rights_not_verified", {u["code"] for u in spec["unknowns"]})
        self.assertFalse(spec["audio_style"]["has_audio"])
        self.assertTrue(spec["summary"]["degraded"])  # no VLM visual verification

    # ---------------------------------------------------------------- validation / safety
    def test_rejects_unsupported_extension(self):
        from app.services.analysis import AnalysisError

        with self.assertRaises(AnalysisError) as ctx:
            self.analysis.prepare_upload(b"not a video", "notes.txt", self.work)
        self.assertEqual(ctx.exception.code, "unsupported_format")
        self.assertEqual(ctx.exception.status_code, 422)

    def test_rejects_oversized_upload(self):
        from app.services.analysis import AnalysisError

        original = self.analysis.max_upload_bytes
        self.analysis.max_upload_bytes = lambda: 10
        try:
            with self.assertRaises(AnalysisError) as ctx:
                self.analysis.prepare_upload(b"0123456789abcdef", "clip.mp4", self.work)
        finally:
            self.analysis.max_upload_bytes = original
        self.assertEqual(ctx.exception.code, "file_too_large")
        self.assertEqual(ctx.exception.status_code, 413)

    def test_rejects_too_long_upload(self):
        from app.services.analysis import AnalysisError

        original = self.analysis.max_duration_seconds
        self.analysis.max_duration_seconds = lambda: 1.0
        try:
            with self.assertRaises(AnalysisError) as ctx:
                self.analysis.prepare_upload(self.video_bytes, "clip.mp4", self.work)
        finally:
            self.analysis.max_duration_seconds = original
        self.assertEqual(ctx.exception.code, "duration_too_long")
        self.assertEqual(ctx.exception.status_code, 422)

    def test_rejects_non_allowlisted_url_without_network(self):
        from app.services.analysis import AnalysisError

        with self.assertRaises(AnalysisError) as ctx:
            self.analysis.download_url("http://example.com/video.mp4", self.work)
        self.assertEqual(ctx.exception.code, "host_not_allowed")
        self.assertEqual(ctx.exception.status_code, 422)

    def test_downloads_allowlisted_url_and_probes_it(self):
        import functools
        import http.server
        import threading

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(self.tmp))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        os.environ["STYLE_ANALYSIS_ALLOWED_HOSTS"] = "127.0.0.1"
        try:
            url = f"http://127.0.0.1:{server.server_port}/clip.mp4"
            source = self.analysis.download_url(url, self.work / "download")
            self.assertEqual(source.kind, "url")
            self.assertEqual(source.url, url)
            self.assertEqual(source.size_bytes, len(self.video_bytes))
            self.assertGreater(source.duration_seconds, 3.0)
            self.assertEqual(source.width, 320)
            self.assertEqual(source.height, 240)
        finally:
            server.shutdown()
            server.server_close()

    def test_download_rejects_non_video_content_type(self):
        import functools
        import http.server
        import threading

        (self.work / "note.txt").write_text("not a video", encoding="utf-8")
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(self.work))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        os.environ["STYLE_ANALYSIS_ALLOWED_HOSTS"] = "127.0.0.1"
        try:
            url = f"http://127.0.0.1:{server.server_port}/note.txt"
            with self.assertRaises(self.analysis.AnalysisError) as ctx:
                self.analysis.download_url(url, self.work / "download2")
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(ctx.exception.code, "unsupported_media")

    def test_run_rea_video_is_analysis_only_and_parses_breakdown(self):
        from app.services.analysis import AnalysisOptions, prepare_source, run_rea_video

        source = prepare_source(file_path=str(self.video), dest_dir=self.work / "src")
        breakdown, diagnostics = run_rea_video(
            source, self.work / "work", AnalysisOptions(timeout_seconds=60, workers=2)
        )
        argv = json.loads(Path(os.environ["FIXTURE_ARGV"]).read_text(encoding="utf-8"))
        self.assertEqual(argv[0], "decompose")
        self.assertFalse(argv[0] in {"remake", "remake-plan", "remake-run", "capsule-draft", "capsule", "plan", "assemble", "code-remake", "drive"})
        forbidden = {"remake", "remake-plan", "remake-run", "capsule-draft", "capsule", "plan", "assemble", "code-remake", "drive"}
        self.assertFalse(forbidden & set(argv))
        self.assertEqual(breakdown["tool"]["name"], "rea-video")
        self.assertEqual(diagnostics["engine_version"], "0.1.0")
        self.assertIn("models", diagnostics)

    def test_missing_rea_video_is_clear_unavailable(self):
        from app.services.analysis import AnalysisError, check_rea_video

        os.environ["STYLE_ANALYSIS_REA_VIDEO_BIN"] = "/nonexistent/rea-video"
        with self.assertRaises(AnalysisError) as ctx:
            check_rea_video()
        self.assertEqual(ctx.exception.code, "rea_video_not_installed")
        self.assertEqual(ctx.exception.status_code, 503)

    def test_missing_ffprobe_is_clear_unavailable(self):
        from app.services.analysis import AnalysisError, probe_media

        original = self.analysis.shutil.which
        self.analysis.shutil.which = lambda _: None
        try:
            with self.assertRaises(AnalysisError) as ctx:
                probe_media(self.video)
        finally:
            self.analysis.shutil.which = original
        self.assertEqual(ctx.exception.code, "ffprobe_not_installed")
        self.assertEqual(ctx.exception.status_code, 503)

    # ---------------------------------------------------------------- persistence / worker
    def _insert_queued_analysis(self, project, options, storage_path: str):
        import uuid

        from app.models import StyleAnalysis

        with self.SessionLocal() as s:
            row = StyleAnalysis(
                org_id=project.org_id,
                project_id=project.id,
                source_kind="upload",
                source_filename="clip.mp4",
                storage_path=storage_path,
                sha256="0" * 64,
                size_bytes=len(self.video_bytes),
                duration_seconds=4.0,
                width=320,
                height=240,
                fps=10.0,
                status="queued",
                options=options,
                diagnostics={},
            )
            s.add(row)
            s.commit()
            return row.id

    def test_worker_persists_template_version_shots_and_unknowns(self):
        from app.models import StyleAnalysis, StyleShot, StyleTemplate, StyleTemplateVersion, StyleUnknown

        org, project = self._org()
        user = self._user(org)
        row_id = self._create(
            file=self._upload(), create_template=True, user=user, org=org, project=project
        )["id"]
        row = self._wait(row_id)
        self.assertEqual(row.status, "succeeded")
        self.assertEqual(row.error_code, None)

        with self.SessionLocal() as s:
            template = s.get(StyleTemplate, row.template_id)
            version = s.get(StyleTemplateVersion, row.template_version_id)
            self.assertIsNotNone(template)
            self.assertIsNotNone(version)
            self.assertEqual(version.version, "1.0.0")
            self.assertEqual(version.spec["summary"]["shot_count"], 2)
            shots = s.query(StyleShot).filter(StyleShot.analysis_id == row.id).order_by(StyleShot.index).all()
            unknowns = s.query(StyleUnknown).filter(StyleUnknown.analysis_id == row.id).all()
            self.assertEqual(len(shots), 2)
            self.assertEqual([shot.index for shot in shots], [1, 2])
            self.assertTrue(all(shot.template_id == template.id for shot in shots))
            codes = {unknown.code for unknown in unknowns}
            self.assertIn("low_confidence_method:2", codes)
            self.assertIn("rights_not_verified", codes)
            self.assertEqual(len(row.result["shots"]), 2)
            self.assertEqual(len(row.result["unknowns"]), 3)

    def test_worker_can_skip_template_but_still_persist(self):
        from app.models import StyleAnalysis, StyleShot, StyleUnknown

        org, project = self._org()
        user = self._user(org)
        row_id = self._create(
            file=self._upload(), create_template=False, user=user, org=org, project=project
        )["id"]
        row = self._wait(row_id)
        self.assertEqual(row.status, "succeeded")
        self.assertIsNone(row.template_id)
        self.assertIsNone(row.template_version_id)
        with self.SessionLocal() as s:
            self.assertEqual(s.query(StyleShot).filter(StyleShot.analysis_id == row.id).count(), 2)
            self.assertGreater(s.query(StyleUnknown).filter(StyleUnknown.analysis_id == row.id).count(), 0)

    def test_worker_records_missing_rea_video_as_unavailable(self):
        from app.models import StyleAnalysis, StyleTemplate, StyleTemplateVersion

        org, project = self._org()
        row_id = self._insert_queued_analysis(
            project,
            {"create_template": True, "vlm": False, "ocr_lang": "en", "stems": False, "asr": False,
             "timeout_seconds": 60, "workers": 2, "cleanup": True, "keep_failed": False},
            str(self.video),
        )
        os.environ["STYLE_ANALYSIS_REA_VIDEO_BIN"] = "/nonexistent/rea-video"
        self.router._execute_analysis(str(row_id))
        with self.SessionLocal() as s:
            row = s.get(StyleAnalysis, row_id)
            self.assertEqual(row.status, "unavailable")
            self.assertEqual(row.error_code, "rea_video_not_installed")
            self.assertIsNone(row.template_id)
            self.assertEqual(s.query(StyleTemplateVersion).filter(StyleTemplateVersion.analysis_id == row_id).count(), 0)

    def test_worker_records_bad_exit_as_failed(self):
        from app.models import StyleAnalysis

        os.environ["STYLE_ANALYSIS_REA_VIDEO_BIN"] = str(FAKE_FAIL_BIN)
        org, project = self._org()
        row_id = self._insert_queued_analysis(
            project,
            {"create_template": True, "vlm": False, "ocr_lang": "en", "stems": False, "asr": False,
             "timeout_seconds": 60, "workers": 2, "cleanup": True, "keep_failed": False},
            str(self.video),
        )
        self.router._execute_analysis(str(row_id))
        with self.SessionLocal() as s:
            row = s.get(StyleAnalysis, row_id)
            self.assertEqual(row.status, "failed")
            self.assertEqual(row.error_code, "analysis_failed")
            self.assertIn("exited with code 3", row.error_message or "")

    def test_worker_records_missing_source_as_failed(self):
        from app.models import StyleAnalysis

        org, project = self._org()
        row_id = self._insert_queued_analysis(
            project,
            {"create_template": True, "vlm": False, "ocr_lang": "en", "stems": False, "asr": False,
             "timeout_seconds": 60, "workers": 2, "cleanup": True, "keep_failed": False},
            str(self.work / "does-not-exist.mp4"),
        )
        self.router._execute_analysis(str(row_id))
        with self.SessionLocal() as s:
            row = s.get(StyleAnalysis, row_id)
            self.assertEqual(row.status, "failed")
            self.assertEqual(row.error_code, "source_unavailable")

    def test_router_requires_exactly_one_source(self):
        from fastapi import HTTPException

        org, project = self._org()
        user = self._user(org)
        with self.assertRaises(HTTPException) as ctx:
            self._create(file=None, url=None, user=user, org=org, project=project)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.detail["code"], "source_required")

    def test_router_rejects_non_allowlisted_url(self):
        from fastapi import HTTPException

        org, project = self._org()
        user = self._user(org)
        with self.assertRaises(HTTPException) as ctx:
            self._create(url="http://example.com/video.mp4", user=user, org=org, project=project)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(ctx.exception.detail["code"], "host_not_allowed")

    def test_router_accepts_upload_and_polling_returns_spec(self):
        from app.models import StyleAnalysis

        org, project = self._org()
        user = self._user(org)
        created = self._create(file=self._upload(), user=user, org=org, project=project)
        self.assertEqual(created["status"], "queued")
        row = self._wait(created["id"])
        self.assertEqual(row.status, "succeeded")
        out = self.router._analysis_out(row)
        self.assertEqual(out["status"], "succeeded")
        self.assertEqual(out["summary"]["shot_count"], 2)
        self.assertIsNotNone(out["template_id"])
        spec = self.router.get_analysis_spec(created["id"], user=user, db=self.SessionLocal())
        self.assertEqual(len(spec["spec"]["shots"]), 2)
        self.assertIn("prompts", spec["spec"])


def uuid4_hex() -> str:
    import uuid

    return uuid.uuid4().hex[:8]


if __name__ == "__main__":
    unittest.main(verbosity=2)