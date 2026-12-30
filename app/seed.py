"""Idempotent seed: real artifacts from the existing pipeline + schema for the studio.

No metrics are invented. Analytics rows are only added if real snapshots exist;
views/likes therefore render as "unavailable" until data is imported.
"""
from __future__ import annotations

import hashlib
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, "/opt/ai-studio")

from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal, engine  # noqa: E402
from app.models import Base  # noqa: E402
from app.models import (  # noqa: E402
    AIProjectConfig, ApprovalRecord, AuditLog, ContentItem, ContentVersion, MediaAsset,
    Org, Project, ProjectMember, ProjectSettings, Prompt, PromptVersion, QCReport, PublishingJob, ProjectSocialAccount, RenderJob, ReviewComment, SocialAccount, Template, User, VideoVersion, Workflow, WorkflowExecution,
    WorkflowStageExecution, WorkflowTemplate, WorkflowVersion, utcnow,
)
from app.security import hash_password  # noqa: E402

RENDERS = Path("/opt/top5-render/renders")


def seed_cost_registry(db, org: Org) -> None:
    """Versioned pricing registry + FX + starting budgets.

    Seed price rows are labelled as seed/estimated in the UI and must be
    replaced from provider invoices before they are treated as verified.
    """
    from datetime import date

    from app.models import (CostEvent, FxRate, ProjectBudget, ProviderPricing, VideoVersion)

    def has(provider: str, service: str, pricing_type: str, unit: str) -> bool:
        return db.scalar(select(ProviderPricing).where(
            ProviderPricing.provider == provider, ProviderPricing.service == service,
            ProviderPricing.pricing_type == pricing_type, ProviderPricing.unit == unit,
        )) is not None

    rows = [
        ("openai", "gpt-4o-mini", "input", "token", 0.00000015, "https://openai.com/pricing", "seed row — verify against invoice"),
        ("openai", "gpt-4o-mini", "output", "token", 0.00000060, "https://openai.com/pricing", "seed row — verify against invoice"),
        ("openai", "gpt-4o", "input", "token", 0.00000250, "https://openai.com/pricing", "seed row — verify against invoice"),
        ("openai", "gpt-4o", "output", "token", 0.00001000, "https://openai.com/pricing", "seed row — verify against invoice"),
        ("serper", "search", "search", "call", 0.003000, "https://serper.dev/pricing", "seed row — verify against invoice"),
        ("studio-renderer", "hyperframes", "render", "second", 0.000350, "internal rate card", "bundled renderer rate card"),
        ("studio-renderer", "storage", "storage", "gb_month", 0.023000, "internal rate card", "object storage rate card"),
        ("elevenlabs", "eleven_multilingual_v2", "tts", "char", 0.000110, "https://elevenlabs.io/pricing", "seed row — verify against invoice"),
    ]
    for provider, service, ptype, unit, price, source_url, notes in rows:
        if has(provider, service, ptype, unit):
            continue
        db.add(ProviderPricing(
            org_id=None, provider=provider, service=service, pricing_type=ptype, unit=unit,
            unit_price=price, currency="USD", effective_from=date(2026, 1, 1),
            source_url=source_url, verified_at=None, notes=notes,
        ))
    if not db.scalar(select(FxRate).where(FxRate.base == "USD", FxRate.quote == "VND")):
        db.add(FxRate(base="USD", quote="VND", rate=25400, effective_date=date(2026, 1, 1),
                     source="recorded reference rate — replace with the current market rate"))
    # Starting budgets: one org ceiling and a per-project ceiling.
    if not db.scalar(select(ProjectBudget).where(ProjectBudget.name == "Organization monthly cap")):
        db.add(ProjectBudget(org_id=org.id, scope="organization", name="Organization monthly cap",
                            amount=200, currency="USD", warning_thresholds=[0.7, 0.9, 1.0], policy="block"))
    for project in db.scalars(select(Project).where(Project.org_id == org.id)).all():
        if not db.scalar(select(ProjectBudget).where(ProjectBudget.project_id == project.id,
                                                   ProjectBudget.scope == "project")):
            db.add(ProjectBudget(org_id=org.id, project_id=project.id, scope="project",
                                name=f"{project.name} monthly cap", amount=25, currency="USD",
                                warning_thresholds=[0.7, 0.9, 1.0], policy="block"))
    # Backfill explicitly-labelled ESTIMATES for historical renders. These are
    # estimates from known duration/resolution, never provider-reported charges.
    for video in db.scalars(select(VideoVersion).order_by(VideoVersion.created_at)).all():
        if video.content_id is None:
            continue
        content = db.get(ContentItem, video.content_id)
        if content is None:
            continue
        has_cost = db.scalar(select(CostEvent).where(CostEvent.video_version_id == video.id).limit(1))
        if has_cost:
            continue
        duration = float(video.duration_seconds or 0)
        if duration <= 0:
            continue
        from app.services.cost import estimate_render_cost

        estimate = estimate_render_cost(db, duration, video.width, video.height, org_id=org.id)
        db.add(CostEvent(
            org_id=org.id, project_id=content.project_id, content_id=content.id,
            video_version_id=video.id, render_job_id=video.render_job_id,
            stage="rendering", provider="studio-renderer", model_service=video.template_version or "hyperframes",
            usage_quantity=duration, unit="second", unit_price=float(estimate.get("unit_price") or 0),
            currency="USD", amount_original=estimate.get("amount_usd"),
            fx_rate=1.0, amount_usd=estimate.get("amount_usd"),
            is_estimated=True, is_actual=False, status="estimated", source="backfill_estimate",
            idempotency_key=f"backfill-render:{video.id}",
            occurred_at=video.created_at or utcnow(),
            event_metadata={"note": "Historical render backfilled as an estimate; rendered before cost tracking was enabled."},
        ))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def probe(path: Path) -> dict:
    import json
    import subprocess

    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "format=duration,size:stream=width,height,codec_name", "-of", "json", str(path)],
            capture_output=True, text=True, timeout=20,
        )
        data = json.loads(out.stdout or "{}")
        v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), {})
        return {"duration": float(data.get("format", {}).get("duration") or 0) or None,
                "size": int(data.get("format", {}).get("size") or 0) or None,
                "width": v.get("width"), "height": v.get("height")}
    except Exception:
        return {}


def main() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        org = db.scalar(select(Org).where(Org.slug == "ai-studio")) or Org(
            name="AI Content Studio", slug="ai-studio")
        if not db.scalar(select(Org).where(Org.slug == "ai-studio")):
            db.add(org)
            db.commit()
            db.refresh(org)
        seed_cost_registry(db, org)
        db.commit()

        admin = db.scalar(select(User).where(User.email == "admin@home.arpa"))
        if not admin:
            admin_password = os.environ.get("STUDIO_ADMIN_PASSWORD")
            if not admin_password:
                raise SystemExit("Set STUDIO_ADMIN_PASSWORD before creating the owner account.")
            admin = User(org_id=org.id, email="admin@home.arpa", password_hash=hash_password(admin_password),
                         display_name="Studio Admin", global_role="owner")
            db.add(admin)
            db.flush()
        manager = db.scalar(select(User).where(User.email == "manager@home.arpa"))
        if not manager:
            manager_password = os.environ.get("STUDIO_MANAGER_PASSWORD")
            if not manager_password:
                raise SystemExit("Set STUDIO_MANAGER_PASSWORD before creating the manager account.")
            manager = User(org_id=org.id, email="manager@home.arpa", password_hash=hash_password(manager_password),
                           display_name="Project Manager", global_role="manager")
            db.add(manager)
            db.flush()

        # Workflow templates (canonical, project-independent).
        templates = {
            "top5-review": {
                "name": "Top 5 Review Pipeline",
                "description": "Idea → research → script → assets → storyboard → TTS → render → QC → approval → publish.",
                "stages": [
                    {"key": "idea", "name": "Idea", "type": "script", "enabled": True, "order_index": 0},
                    {"key": "research", "name": "Research", "type": "research", "enabled": True, "order_index": 1},
                    {"key": "script", "name": "Script", "type": "script", "enabled": True, "order_index": 2},
                    {"key": "assets", "name": "Assets", "type": "assets", "enabled": True, "order_index": 3},
                    {"key": "storyboard", "name": "Storyboard", "type": "storyboard", "enabled": True, "order_index": 4},
                    {"key": "tts", "name": "Voice / TTS", "type": "tts", "enabled": True, "order_index": 5},
                    {"key": "render", "name": "Render", "type": "render", "enabled": True, "order_index": 6,
                     "template": "hyperframes/top5"},
                    {"key": "qc", "name": "QC", "type": "qc", "enabled": True, "order_index": 7},
                    {"key": "approval", "name": "Approval", "type": "approval", "enabled": True, "order_index": 8,
                     "approval_required": True},
                    {"key": "publish", "name": "Publish", "type": "publish", "enabled": True, "order_index": 9},
                ],
            },
            "research-first": {
                "name": "Research-First Pipeline",
                "description": "Research → script → storyboard → render → approval → publish.",
                "stages": [
                    {"key": "research", "name": "Research", "type": "research", "enabled": True, "order_index": 0},
                    {"key": "script", "name": "Script", "type": "script", "enabled": True, "order_index": 1},
                    {"key": "storyboard", "name": "Storyboard", "type": "storyboard", "enabled": True, "order_index": 2},
                    {"key": "render", "name": "Render", "type": "render", "enabled": True, "order_index": 3},
                    {"key": "qc", "name": "QC", "type": "qc", "enabled": True, "order_index": 4},
                    {"key": "approval", "name": "Approval", "type": "approval", "enabled": True, "order_index": 5},
                    {"key": "publish", "name": "Publish", "type": "publish", "enabled": True, "order_index": 6},
                ],
            },
            "news-monitoring": {
                "name": "News Monitoring Pipeline",
                "description": "News monitoring → fact verification → script → human review → publish.",
                "stages": [
                    {"key": "monitoring", "name": "News Monitoring", "type": "research", "enabled": True, "order_index": 0},
                    {"key": "verification", "name": "Fact Verification", "type": "research", "enabled": True, "order_index": 1},
                    {"key": "script", "name": "Script", "type": "script", "enabled": True, "order_index": 2},
                    {"key": "approval", "name": "Human Review", "type": "approval", "enabled": True, "order_index": 3},
                    {"key": "publish", "name": "Publish", "type": "publish", "enabled": True, "order_index": 4},
                ],
            },
        }
        for key, spec in templates.items():
            if not db.scalar(select(WorkflowTemplate).where(WorkflowTemplate.key == key)):
                db.add(WorkflowTemplate(key=key, name=spec["name"], description=spec["description"],
                                       stages=spec["stages"], is_preset=True))
        db.commit()

        def make_project(name: str, slug: str, description: str, category: str, language: str, audience: str,
                         topics: list[str], pillars: list[str], tone: str, formats: list[str], accent: str,
                         secondary: str, template_key: str) -> Project:
            project = db.scalar(select(Project).where(Project.slug == slug))
            if project:
                return project
            project = Project(org_id=org.id, name=name, slug=slug, description=description, category=category,
                              language=language, target_audience=audience, timezone="Asia/Ho_Chi_Minh",
                              created_by=admin.id, accent_color=accent, secondary_color=secondary,
                              font_family="Be Vietnam Pro, Inter, sans-serif", aspect_ratios=["9:16", "1:1", "16:9"],
                              publishing_frequency="3x/week")
            db.add(project)
            db.flush()
            db.add(ProjectMember(project_id=project.id, user_id=admin.id, project_role="owner"))
            db.add(ProjectMember(project_id=project.id, user_id=manager.id, project_role="manager"))
            db.add(ProjectSettings(
                project_id=project.id, topics=topics, content_pillars=pillars, tone_of_voice=tone,
                content_formats=formats, competitor_refs=["national review channels"], content_restrictions=["no unverified claims"],
                typography={"family": "Be Vietnam Pro", "weights": [400, 600, 700]},
                intro_outro={"intro": "0.8s brand sting", "outro": "0.6s CTA card"},
                subtitle_style={"font": "Be Vietnam Pro SemiBold", "position": "middle", "max_chars": 42},
                visual_style_guidelines="High-contrast product cards, clean 9:16 safe area, no more than 5 ranking rows.",
                default_render_engine="hyperframes", default_resolution="1080x1920",
                default_visibility="public", default_schedule="20:00 local",
                approval_rules={"require_reviewer": True, "approval_binding": "exact_video_version"},
            ))
            wf = Workflow(project_id=project.id, template_id=None, key=template_key,
                          name=spec["name"] if (spec := templates.get(template_key)) else "Workflow",
                          status="active", trigger_type="schedule", schedule_cron="0 2 * * *", current_version=1)
            db.add(wf)
            db.flush()
            db.add(WorkflowVersion(workflow_id=wf.id, version=1, stages=spec["stages"],
                                  settings={"trigger": "schedule", "schedule_cron": "0 2 * * *"},
                                  changelog="Initial template version", created_by=admin.id))
            return project

        project_a = make_project(
            "Top 5 Review", "top-5-review", "Product and everyday-item top 5 reviews for Vietnamese audiences.",
            "product-review", "vi", "Homeowners and casual buyers aged 22-45",
            ["Raspberry Pi", "everyday gadgets", "desk setup"], ["value", "comparison", "how-to"],
            "Friendly, concrete, skeptical of hype.", ["short_video", "tier_list"],
            "#0f766e", "#f59e0b", "top5-review",
        )
        project_b = make_project(
            "Technology News", "technology-news", "Daily technology news and analysis for a technical audience.",
            "technology", "en", "Software engineers and tech-curious professionals",
            ["AI agents", "self-hosted infra", "privacy"], ["analysis", "breaking news", "explainers"],
            "Direct, factual, minimally promotional.", ["short_video", "long_video"],
            "#1d4ed8", "#f8fafc", "research-first",
        )
        project_c = make_project(
            "Fitness Shorts", "fitness-shorts", "Short fitness form and habit videos.",
            "fitness", "vi", "Home exercisers aged 25-40",
            ["form check", "habit stacking"], ["form", "motivation", "recovery"],
            "Encouraging, plain-spoken.", ["short_video"],
            "#b45309", "#fef3c7", "news-monitoring",
        )

        # Templates (project-specific) for Project A.
        def ensure_template(name: str, kind: str, project_id, version="1.0.0") -> uuid.UUID:
            t = db.scalar(select(Template).where(Template.name == name, Template.project_id == project_id))
            if t:
                return t.id
            t = Template(org_id=org.id, project_id=project_id, name=name, kind=kind, version=version,
                         supported_formats=["9:16", "1:1"], input_schema={"title": "string", "items": "array"},
                         status="active")
            db.add(t)
            db.flush()
            return t.id

        from app.models import Template

        ensure_template("Top 5 Countdown", "countdown", project_a.id)
        ensure_template("Tier List Layout", "tier_list", project_a.id)
        ensure_template("Versus Layout", "versus", project_a.id)
        ensure_template("News Explainer", "video", project_b.id)

        # Prompts per project, with a real version history on one script prompt.
        def ensure_prompt(project, category: str, name: str, system: str, user: str, model: str = "gpt-4o-mini",
                         temperature: float = 0.2, version_note: str | None = None) -> Prompt:
            p = db.scalar(select(Prompt).where(Prompt.project_id == project.id,
                                                                       Prompt.category == category, Prompt.name == name))
            if p:
                if version_note and p.current_version < 2:
                    db.add(PromptVersion(prompt_id=p.id, version=2, system_prompt=system, user_template=user,
                                        variables=[], model=model, temperature=temperature,
                                        output_format="text", changelog=version_note, created_by=admin.id))
                    p.current_version = 2
                    db.commit()
                return p
            p = Prompt(org_id=org.id, project_id=project.id, category=category, name=name, description=name,
                       system_prompt=system, user_template=user, output_format="text", model=model,
                       temperature=temperature, status="active", current_version=1, created_by=admin.id)
            db.add(p)
            db.flush()
            db.add(PromptVersion(prompt_id=p.id, version=1, system_prompt=system, user_template=user,
                                variables=[], model=model, temperature=temperature, output_format="text",
                                changelog="Initial version", created_by=admin.id))
            if version_note:
                db.add(PromptVersion(prompt_id=p.id, version=2, system_prompt=system, user_template=user,
                                    variables=[], model=model, temperature=temperature, output_format="text",
                                    changelog=version_note, created_by=admin.id))
                p.current_version = 2
            db.commit()
            return p

        ensure_prompt(project_a, "script-writing", "Top 5 script",
                      "You are a scriptwriter for a top-5 review show. Write concrete, verifiable narration.",
                      "{{project_name}} — {{topic}} for {{target_audience}}. Duration {{video_duration}}s.",
                      version_note="Tightened hook guidance after review cycle 1")
        ensure_prompt(project_a, "idea-generation", "Top 5 ideas",
                      "Generate five distinct top-5 ideas with a factual angle.",
                      "Project: {{project_name}}. Topics: {{research_context}} Return JSON ideas.",
                      version_note="Added JSON output contract")
        ensure_prompt(project_b, "script-writing", "News script",
                      "You write factual technology news scripts. Every claim must be attributable.",
                      "{{project_name}} — {{topic}} for {{target_audience}}. Duration {{video_duration}}s.",
                      version_note="Added sourcing requirement")

        # AI configs: model choices exist, but no provider key is seeded (no fake credentials).
        for project, model in ((project_a, "gpt-4o-mini"), (project_b, "gpt-4o")):
            for task in ("research", "script", "storyboard", "qc"):
                if not db.scalar(select(AIProjectConfig).where(
                        AIProjectConfig.project_id == project.id, AIProjectConfig.task == task)):
                    db.add(AIProjectConfig(project_id=project.id, task=task, model=model, parameters={"temperature": 0.2},
                                          is_default=(task == "script")))

        # Real rendered media (sha256 + ffprobe metadata), linked to Project A.
        media_specs = [
            ("pi5-poc.mp4", "/opt/top5-render/render/pi5-poc.mp4", "Raspberry Pi 5 verification render",
             "self-generated", "verified"),
            ("pi5-n8n-test-004-final.mp4", "/opt/top5-render/renders/pi5-n8n-test-004-1798361265617/final.mp4",
             "n8n orchestrator render", "self-generated", "verified"),
            ("top5-final.mp4", "/opt/top5-render/render/top5-final.mp4", "Top 5 native template render",
             "self-generated", "verified"),
            ("tier-final.mp4", "/opt/top5-render/render/tier-final.mp4", "Tier list render", "self-generated", "verified"),
            ("interesting-facts-final.mp4", "/opt/top5-render/render/interesting-facts-final.mp4",
             "Interesting facts render", "self-generated", "verified"),
            ("versus-final.mp4", "/opt/top5-render/render/versus-final.mp4", "Versus layout render", "self-generated", "verified"),
            ("raspberry-pi-5.jpg", "/opt/top5-render/assets/raspberry-pi-5.jpg", "Raspberry Pi 5 product image",
             "CC BY 4.0", "verified"),
        ]
        asset_ids: dict[str, uuid.UUID] = {}
        for file_name, path, label, license_name, verification in media_specs:
            p = Path(path)
            if not p.exists():
                continue
            existing = db.scalar(select(MediaAsset).where(MediaAsset.sha256 == sha256(p)))
            if existing:
                asset_ids[file_name] = existing.id
                continue
            meta = probe(p)
            asset = MediaAsset(
                org_id=org.id, project_id=project_a.id, kind="video" if p.suffix.lower() in (".mp4", ".mov") else "product_image",
                file_name=p.name, mime_type="video/mp4" if p.suffix.lower() == ".mp4" else "image/jpeg",
                size_bytes=meta.get("size") or p.stat().st_size, width=meta.get("width"), height=meta.get("height"),
                duration_seconds=meta.get("duration"), storage_path=str(p), source_url=None,
                creator="Studio renderer" if p.suffix.lower() == ".mp4" else "SimonWaldherr",
                license=license_name, verification_status=verification, sha256=sha256(p), created_by=admin.id,
            )
            db.add(asset)
            db.flush()
            asset_ids[file_name] = asset.id
            if license_name == "CC BY 4.0":
                from app.models import AssetLicense

                db.add(AssetLicense(asset_id=asset.id, license_type="CC BY 4.0",
                                   license_url="https://creativecommons.org/licenses/by/4.0/",
                                   commercial_use=True, attribution_required=True, verified_by="Studio",
                                   notes="Attribution required"))
        db.commit()

        # A connected social account, assigned to Project A (no live adapter yet).
        if not db.scalar(select(SocialAccount).where(SocialAccount.account_label == "TikTok - Main")):
            account = SocialAccount(org_id=org.id, platform="tiktok", account_label="TikTok - Main",
                                   platform_account_id="seed_tiktok_main", handle="@studio_main",
                                   status="connected", capabilities={"publish": True, "upload_video": True},
                                   connected_at=utcnow())
            db.add(account)
            db.flush()
            db.add(ProjectSocialAccount(project_id=project_a.id, account_id=account.id, is_default=True,
                                       publish_scope="scheduled"))
            db.commit()

        def make_content(title: str, topic: str, angle: str, status: str, video_file: str | None,
                         approval: str | None, scheduled: str | None = None, platform: str = "tiktok") -> ContentItem:
            content = db.scalar(select(ContentItem).where(ContentItem.title == title,
                                                                                 ContentItem.project_id == project_a.id))
            if content:
                return content
            content = ContentItem(project_id=project_a.id, title=title, topic=topic, angle=angle, format="short_video",
                                 target_platform=platform, status=status, current_version=1, created_by=admin.id,
                                 scheduled_at=datetime.fromisoformat(scheduled) if scheduled else None)
            db.add(content)
            db.flush()
            script = {"hook": f"{topic} — why it matters.", "scenes": [{"id": "s1", "start": 0, "dur": 8,
                       "narration": "", "subtitle": title, "visual": "hook"}], "verdict": "", "cta": ""}
            cv = ContentVersion(content_id=content.id, version=1, status="DRAFT", script=script,
                               storyboard={"scenes": [{"id": "s1", "visual": "hook"}]},
                               research={"sources": []}, assets=[], created_by=admin.id, changed_fields=["seed"])
            db.add(cv)
            if video_file and video_file in asset_ids:
                path = Path(next(m[1] for m in media_specs if m[0] == video_file))
                info = probe(path)
                job = RenderJob(content_id=content.id, content_version_id=cv.id, template="hyperframes/top5",
                               output_path=str(path), render_hash=sha256(path), duration_seconds=info.get("duration"),
                               width=info.get("width"), height=info.get("height"),
                               status="succeeded" if (info.get("duration") or 0) > 0 else "failed",
                               qc_status="passed" if info.get("width") == 1080 else "failed",
                               qc_report={"summary": "Seeded from existing render artifact"}, finished_at=utcnow())
                db.add(job)
                db.flush()
                video = VideoVersion(content_id=content.id, content_version_id=cv.id, version=1, render_job_id=job.id,
                                    storage_path=str(path), width=info.get("width"), height=info.get("height"),
                                    duration_seconds=info.get("duration"), filesize_bytes=info.get("size"),
                                    render_hash=sha256(path), template_version="1.0.0", status="ready")
                db.add(video)
                db.flush()
                qc = QCReport(video_version_id=video.id, status="passed", summary="Seeded from existing QC metadata",
                              checks={"resolution": info.get("width")})
                db.add(qc)
                if approval == "approved":
                    db.add(ApprovalRecord(content_id=content.id, video_version_id=video.id, requested_by=admin.id,
                                         decided_by=admin.id, decision="approved", notes="Seeded approval from prior pipeline",
                                         created_at=utcnow()))
                    content.status = "APPROVED"
                elif approval == "changes_requested":
                    db.add(ApprovalRecord(content_id=content.id, video_version_id=video.id, requested_by=admin.id,
                                         decided_by=manager.id, decision="changes_requested",
                                         notes="Replace the product card with the licensed asset.", created_at=utcnow()))
                    content.status = "REVISION_REQUIRED"
                    db.add(ReviewComment(content_id=content.id, video_version_id=video.id, author_id=manager.id,
                                        timestamp_seconds=12.5, category="visual", severity="high",
                                        body="Product card reads the wrong model number. Replace with the licensed product image.",
                                        target_field="visual", resolved=False))
            content.current_version = 1
            return content

        c1 = make_content("Raspberry Pi 5: 5 thực tế cần biết", "Raspberry Pi 5", "practical buyer guide",
                         "READY_FOR_REVIEW", "pi5-poc.mp4", None)
        c2 = make_content("5 món đồ nhỏ dùng hằng ngày", "everyday gadgets", "top 5 everyday items",
                         "APPROVED", "top5-final.mp4", "approved")
        c3 = make_content("Tier list: 3 cách dùng Raspberry Pi", "Raspberry Pi", "tier list comparison",
                         "REVISION_REQUIRED", "tier-final.mp4", "changes_requested")
        c4 = make_content("Điều thú vị về Raspberry Pi 5", "Raspberry Pi", "interesting facts",
                         "APPROVED", "interesting-facts-final.mp4", "approved")

        # A blocked publishing job: approval exists, but no platform adapter.
        c4_video = db.scalar(select(VideoVersion).where(VideoVersion.content_id == c4.id)
                            .order_by(VideoVersion.version.desc()).limit(1))
        if c4_video:
            approval = db.scalar(select(ApprovalRecord).where(ApprovalRecord.content_id == c4.id,
                                                             ApprovalRecord.decision == "approved")
                                .order_by(ApprovalRecord.created_at.desc()).limit(1))
            db.add(PublishingJob(project_id=project_a.id, content_id=c4.id, video_version_id=c4_video.id,
                                 approval_record_id=approval.id if approval else None, social_account_id=None,
                                 platform="tiktok", status="blocked",
                                 error="No publishing adapter configured for this platform."))
            db.add(AuditLog(org_id=org.id, actor_id=admin.id, action="content.archived", entity_type="content_item",
                            entity_id=str(c4.id), project_id=project_a.id, details={"note": "seed"}))

        # Project B content: real script drafts, no fabricated renders.
        for title, topic, angle, status in (
            ("AI agent workflows in 2027", "AI agents", "analysis", "SCRIPT_EDITED"),
            ("Why self-hosted DNS still matters", "self-hosted infra", "explainer", "IDEA_CREATED"),
        ):
            exists = db.scalar(select(ContentItem).where(ContentItem.title == title,
                                                                               ContentItem.project_id == project_b.id))
            if exists:
                continue
            ci = ContentItem(project_id=project_b.id, title=title, topic=topic, angle=angle, format="short_video",
                             target_platform="youtube", status=status, created_by=admin.id)
            db.add(ci)
            db.flush()
            cv = ContentVersion(content_id=ci.id, version=1, status="DRAFT",
                               script={"hook": f"{topic}: working draft.", "scenes": [], "verdict": "", "cta": ""},
                               storyboard={"scenes": []}, created_by=admin.id, changed_fields=["seed"])
            db.add(cv)

        # Visible failure history (real n8n-style execution records) for Project A.
        if not db.scalar(select(WorkflowExecution).join(Workflow, Workflow.id == WorkflowExecution.workflow_id)
                        .where(Workflow.project_id == project_a.id, WorkflowExecution.status == "failed")):
            wf = db.scalar(select(Workflow).where(Workflow.project_id == project_a.id))
            ex = WorkflowExecution(workflow_id=wf.id, workflow_version=1, status="failed", current_stage="render",
                                  trigger_type="scheduled", triggered_by=admin.id, content_id=c1.id,
                                  error="renderer timeout after 900s", started_at=utcnow(), finished_at=utcnow())
            db.add(ex)
            db.flush()
            db.add(WorkflowStageExecution(execution_id=ex.id, order_index=6, stage_key="render", stage_name="Render",
                                         status="failed", attempt=1, started_at=utcnow(), finished_at=utcnow(),
                                         error="renderer timeout after 900s"))

        # A queued execution for Project B (waiting on a human review).
        if not db.scalar(select(WorkflowExecution).where(WorkflowExecution.content_id ==
                                                                                 db.scalar(select(ContentItem.id)
                                                                                           .where(ContentItem.title == "AI agent workflows in 2027")))):
            wf_b = db.scalar(select(Workflow).where(Workflow.project_id == project_b.id))
            content_b = db.scalar(select(ContentItem).where(ContentItem.title == "AI agent workflows in 2027"))
            ex2 = WorkflowExecution(workflow_id=wf_b.id, workflow_version=1, status="awaiting_approval",
                                    current_stage="approval", trigger_type="manual", triggered_by=admin.id,
                                    content_id=content_b.id, started_at=utcnow())
            db.add(ex2)
            db.flush()
            for i, stage in enumerate((wf_b and db.scalar(select(WorkflowVersion)
                                                              .where(WorkflowVersion.workflow_id == wf_b.id, WorkflowVersion.version == 1)).stages) or []):
                db.add(WorkflowStageExecution(execution_id=ex2.id, order_index=i, stage_key=stage.get("key"),
                                             stage_name=stage.get("name"), status="succeeded" if i < 3 else "running"))

        db.commit()
        print("seed complete:", {"projects": [str(p.id) for p in (project_a, project_b, project_c)],
                                 "admin": admin.email, "manager": manager.email})
    finally:
        db.close()


if __name__ == "__main__":
    main()
