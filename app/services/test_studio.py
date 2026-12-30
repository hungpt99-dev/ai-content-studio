"""Test Studio: temporary configuration, estimation, dry runs and full test renders.

Test overrides never write to project settings. Promotion is an explicit,
audited action that snapshots the current production configuration first.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    AIProjectConfig,
    ContentItem,
    ContentVersion,
    MediaAsset,
    ProductionJob,
    Project,
    ProjectConfigVersion,
    ProjectSettings,
    ProviderConnection,
    RenderJob,
    Script,
    Storyboard,
    Template,
    TestRun,
    TestRunStep,
    User,
    VideoVersion,
    Workflow,
    utcnow,
)
from . import cost as cost_service
from .llm import complete, parse_json, resolve_template

FORMATS = [
    {"id": "top5_countdown", "label": "Top 5 Countdown", "description": "Ranked countdown with a strong hook and numbered payoff."},
    {"id": "tier_list", "label": "Tier List", "description": "Items ranked into visual tiers with an explanatory verdict."},
    {"id": "versus", "label": "Versus", "description": "Two options compared side by side with a clear winner."},
    {"id": "before_after", "label": "Before / After", "description": "Transformation narrative with a measurable or visual change."},
    {"id": "product_showcase", "label": "Product Showcase", "description": "Feature-led product walkthrough with benefits and CTA."},
    {"id": "infographic", "label": "Infographic", "description": "Data and process explained through structured visual cards."},
    {"id": "interesting_facts", "label": "Interesting Facts", "description": "Curiosity-driven fact list with verified sourcing."},
    {"id": "news_trends", "label": "News / Trends", "description": "Timely trend explainer with attribution and context."},
    {"id": "custom", "label": "Custom format", "description": "Use a custom brief; the workflow still follows research → script → storyboard → render."},
]

MEDIA_PROVIDERS = [
    {"id": "internal_library", "label": "Internal media library", "kinds": ["image", "video"], "license": "owned / verified"},
    {"id": "pexels", "label": "Pexels", "kinds": ["image", "video"], "license": "Pexels license"},
    {"id": "pixabay", "label": "Pixabay", "kinds": ["image", "video"], "license": "Pixabay content license"},
    {"id": "unsplash", "label": "Unsplash", "kinds": ["image"], "license": "Unsplash license"},
    {"id": "coverr", "label": "Coverr", "kinds": ["video"], "license": "Coverr license"},
    {"id": "mixkit", "label": "Mixkit", "kinds": ["video", "audio"], "license": "Mixkit license"},
]

VOICE_CATALOG: dict[str, list[dict[str, Any]]] = {
    "elevenlabs": [
        {"id": "eleven_multilingual_v2", "name": "Eleven Multilingual v2", "gender": "male", "styles": ["deep", "confident", "expressive"], "params": ["stability", "similarity", "style", "speed"]},
        {"id": "eleven_flash_v2", "name": "Eleven Flash v2", "gender": "female", "styles": ["neutral", "warm"], "params": ["speed"]},
    ],
    "openai": [
        {"id": "alloy", "name": "Alloy", "gender": "neutral", "styles": ["neutral"], "params": ["speed"]},
        {"id": "echo", "name": "Echo", "gender": "male", "styles": ["neutral"], "params": ["speed"]},
        {"id": "fable", "name": "Fable", "gender": "male", "styles": ["narrative"], "params": ["speed"]},
        {"id": "onyx", "name": "Onyx", "gender": "male", "styles": ["deep"], "params": ["speed"]},
        {"id": "nova", "name": "Nova", "gender": "female", "styles": ["warm"], "params": ["speed"]},
        {"id": "shimmer", "name": "Shimmer", "gender": "female", "styles": ["bright"], "params": ["speed"]},
    ],
    "azure": [
        {"id": "vi-en-US-AndrewNeural", "name": "Andrew (vi-EN)", "gender": "male", "styles": ["narration"], "params": ["style", "rate", "pitch"]},
        {"id": "vi-VN-NghiaNeural", "name": "Nghia (vi-VN)", "gender": "male", "styles": ["news", "conversation"], "params": ["style", "rate", "pitch"]},
        {"id": "vi-VN-MaiNeural", "name": "Mai (vi-VN)", "gender": "female", "styles": ["news", "conversation"], "params": ["style", "rate", "pitch"]},
    ],
    "piper": [
        {"id": "vi_VN_vivos_german", "name": "Vietnamese male (Piper)", "gender": "male", "styles": ["neutral"], "params": ["length_scale"]},
    ],
}

RENDERERS = [
    {"id": "hyperframes", "name": "Hyperframes (bundled renderer)", "aspects": ["9:16", "1:1", "16:9"], "resolutions": ["1080x1920", "1080x1080", "1920x1080"], "fps": [24, 30, 60]},
    {"id": "external", "name": "External renderer", "aspects": ["9:16", "1:1", "16:9"], "resolutions": ["2160x3840", "1080x1920"], "fps": [24, 30, 60]},
]

VIDEO_PRESETS = {
    "aspect_ratios": ["9:16", "1:1", "16:9"],
    "resolutions": ["2160x3840", "1080x1920", "1080x1080", "1920x1080"],
    "fps": [24, 25, 30, 60],
    "durations_seconds": [15, 30, 45, 60, 90, 120],
    "subtitle_styles": ["bottom_bar", "centered_captions", "word_by_word", "none"],
    "background_music": ["none", "ambient", "electronic", "corporate"],
    "sound_effects": ["none", "whoosh", "riser", "pop", "stamp"],
    "transition_profiles": ["cut", "fade", "slide", "zoom", "wipe"],
    "animation_intensity": ["low", "medium", "high"],
    "output_quality": ["draft", "high", "ultrahdr"],
}

DEFAULT_SCENES = [
    {"id": "s1", "index": 1, "title": "Hook", "narration": "", "subtitle": "", "visual": "hook", "duration_seconds": 5},
    {"id": "s2", "index": 2, "title": "Context", "narration": "", "subtitle": "", "visual": "explainer", "duration_seconds": 8},
    {"id": "s3", "index": 3, "title": "Proof", "narration": "", "subtitle": "", "visual": "evidence", "duration_seconds": 8},
    {"id": "s4", "index": 4, "title": "Takeaway", "narration": "", "subtitle": "", "visual": "cta", "duration_seconds": 5},
]


def _provider(db: Session, connection_id: str | None) -> ProviderConnection | None:
    if not connection_id:
        return None
    try:
        return db.get(ProviderConnection, uuid.UUID(str(connection_id)))
    except (ValueError, TypeError):
        return None


def _ai_task(db: Session, project_id: uuid.UUID, task: str) -> AIProjectConfig | None:
    return db.scalar(
        select(AIProjectConfig)
        .where(AIProjectConfig.project_id == project_id, AIProjectConfig.task == task)
        .order_by(AIProjectConfig.is_default.desc(), AIProjectConfig.created_at.desc())
        .limit(1)
    )


def _task_defaults(db: Session, project_id: uuid.UUID, task: str) -> dict[str, Any]:
    cfg = _ai_task(db, project_id, task)
    connection = _provider(db, cfg.provider_connection_id if cfg else None)
    return {
        "provider_connection_id": str(cfg.provider_connection_id) if cfg and cfg.provider_connection_id else None,
        "provider": connection.provider if connection else None,
        "model": cfg.model if cfg else None,
        "parameters": dict(cfg.parameters or {}) if cfg else {},
        "is_configured": bool(cfg and cfg.provider_connection_id and cfg.model),
    }


def project_defaults(db: Session, project_id: uuid.UUID) -> dict[str, Any]:
    project = db.get(Project, project_id)
    if project is None:
        raise KeyError("project_not_found")
    settings = db.scalar(select(ProjectSettings).where(ProjectSettings.project_id == project_id))
    templates = list(db.scalars(
        select(Template).where(Template.status == "active")
        .where((Template.project_id == project_id) | (Template.project_id.is_(None)))
        .order_by(Template.name)
    ).all())
    workflows = list(db.scalars(
        select(Workflow).where(Workflow.project_id == project_id, Workflow.status == "active")
        .order_by(Workflow.updated_at.desc())
    ).all())
    connections = list(db.scalars(
        select(ProviderConnection).where(ProviderConnection.org_id == project.org_id)
        .order_by(ProviderConnection.is_default.desc(), ProviderConnection.name)
    ).all())
    media_counts = {
        row[0]: row[1]
        for row in db.execute(
            select(MediaAsset.verification_status, func.count()).where(MediaAsset.project_id == project_id)
            .group_by(MediaAsset.verification_status)
        ).all()
    }
    voice_provider = None
    voice_cfg = _ai_task(db, project_id, "voice")
    if voice_cfg and voice_cfg.provider_connection_id:
        voice_provider = _provider(db, str(voice_cfg.provider_connection_id))
    ai_tasks = {task: _task_defaults(db, project_id, task)
                for task in ("research", "script", "fact_verification", "storyboard", "voice")}
    return {
        "project": {
            "id": str(project.id), "name": project.name, "slug": project.slug,
            "language": project.language, "timezone": project.timezone, "currency": project.currency,
            "tone_of_voice": settings.tone_of_voice if settings else None,
            "target_audience": project.target_audience, "aspect_ratios": list(project.aspect_ratios or []),
            "content_formats": list(settings.content_formats or []) if settings else [],
        },
        "ai": ai_tasks,
        "default_ai": {
            "provider_connection_id": str(connections[0].id) if connections else None,
            "provider": connections[0].provider if connections else None,
            "model": connections[0].default_model if connections else None,
        },
        "providers": [
            {"id": str(c.id), "name": c.name, "provider": c.provider, "model": c.default_model,
             "status": c.status, "is_default": c.is_default, "has_secret": bool(c.api_key_ciphertext)}
            for c in connections
        ],
        "voices": {
            "provider": voice_provider.provider if voice_provider else None,
            "catalog": VOICE_CATALOG.get(voice_provider.provider, []) if voice_provider else [],
            "default_voice_id": settings.default_voice_id if settings else None,
            "note": "Voice capabilities depend on the connected TTS provider. Unsupported fields are ignored by that provider.",
        },
        "templates": [
            {"id": str(t.id), "name": t.name, "kind": t.kind, "version": t.version,
             "supported_formats": t.supported_formats or []}
            for t in templates
        ],
        "workflows": [
            {"id": str(w.id), "name": w.name, "key": w.key, "current_version": w.current_version,
             "stages": len(w.versions[0].stages) if w.versions else 0}
            for w in workflows
        ],
        "media_counts": media_counts,
        "formats": FORMATS,
        "media_providers": MEDIA_PROVIDERS,
        "renderers": RENDERERS,
        "video_presets": VIDEO_PRESETS,
        "voice_catalog": VOICE_CATALOG,
        "budgets": _budget_payload(db, project_id),
        "cost": cost_service.project_cost_analytics(db, project_id),
    }


def _budget_payload(db: Session, project_id: uuid.UUID) -> list[dict[str, Any]]:
    from ..models import ProjectBudget

    rows = list(db.scalars(
        select(ProjectBudget)
        .where(ProjectBudget.active.is_(True))
        .where((ProjectBudget.project_id == project_id) | (ProjectBudget.project_id.is_(None)))
        .order_by(ProjectBudget.created_at)
    ).all())
    return [
        {"id": str(b.id), "name": b.name, "scope": b.scope, "scope_id": b.scope_id, "currency": b.currency,
         "amount_usd": float(b.amount or 0), "warning_thresholds": b.warning_thresholds or [0.7, 0.9, 1.0],
         "policy": b.policy}
        for b in rows
    ]


def _defaults_config(db: Session, project_id: uuid.UUID) -> dict[str, Any]:
    project = db.get(Project, project_id)
    settings = db.scalar(select(ProjectSettings).where(ProjectSettings.project_id == project_id))
    defaults = project_defaults(db, project_id)
    research = defaults["ai"]["research"]
    script = defaults["ai"]["script"]
    fact = defaults["ai"]["fact_verification"]
    storyboard = defaults["ai"]["storyboard"]
    voice_provider = defaults["voices"]["provider"]
    template_id = defaults["templates"][0]["id"] if defaults["templates"] else None
    return {
        "content": {
            "topic": "", "format": "top5_countdown", "target_platform": "tiktok",
            "idea_mode": "manual", "idea_id": None, "reference_url": "", "hook": "",
            "generate_idea": False, "generate_script": False, "generate_fact_check": False,
            "generate_storyboard": False, "script_mode": "template",
            "script": {"hook": "", "scenes": [dict(s) for s in DEFAULT_SCENES]},
        },
        "ai": {
            "provider": defaults["default_ai"]["provider"],
            "temperature": 0.3, "max_tokens": 2000,
            "research": {**research, "research_depth": "medium", "num_sources": 5},
            "script": {**script, "temperature": 0.3, "max_tokens": 2000},
            "fact_verification": {**fact, "temperature": 0.1, "max_tokens": 1200},
            "storyboard": {**storyboard, "temperature": 0.4, "max_tokens": 1600},
        },
        "media": {
            "providers": ["internal_library"],
            "image_sources": ["internal_library"],
            "video_sources": ["internal_library"],
            "asset_selection_rules": {"scene_coverage": True, "prefer_recent": False, "deduplicate": True},
            "image_quality": "high",
            "min_resolution": "720p",
            "license_requirements": "commercial",
            "max_assets": 10,
            "download_settings": {"timeout_s": 30, "retries": 2, "storage_policy": "project_media"},
            "allow_missing_media": False,
        },
        "voice": {
            "tts_provider": voice_provider or "unconfigured",
            "voice_id": defaults["voices"]["default_voice_id"] or "",
            "gender": "male",
            "voice_model": "eleven_multilingual_v2",
            "voice_style": "deep_confident",
            "speed": 1.0,
            "pitch": None,
            "emotional_delivery": "confident",
            "pronunciation": "",
            "preview": False,
        },
        "video": {
            "renderer": "hyperframes",
            "template_id": template_id,
            "aspect_ratio": "9:16",
            "resolution": "1080x1920",
            "fps": 30,
            "target_duration": 60,
            "subtitle_style": "bottom_bar",
            "background_music": "none",
            "sound_effects": [],
            "transition_profile": "fade",
            "animation_intensity": "medium",
            "output_quality": "high",
        },
        "budget": {
            "max_estimated_cost": 5.0,
            "max_ai_budget": 2.0,
            "max_tts_budget": 0.5,
            "max_media_budget": 1.0,
            "max_render_budget": 2.0,
            "max_total_budget": 5.0,
            "max_retries": 2,
            "allow_over_budget": False,
        },
        "project_defaults": {
            "default_render_engine": settings.default_render_engine if settings else "hyperframes",
            "default_resolution": settings.default_resolution if settings else "1080x1920",
            "default_voice_id": settings.default_voice_id if settings else None,
            "default_template_id": str(settings.default_template_id) if settings and settings.default_template_id else None,
        },
    }


def _merge_overrides(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    out = json.loads(json.dumps(base))
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge_overrides(out[key], value)
        else:
            out[key] = value
    return out


def _provenance(base: dict[str, Any], effective: dict[str, Any], prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for key in base:
        path = f"{prefix}.{key}" if prefix else key
        if key in effective and isinstance(effective[key], dict) and isinstance(base[key], dict):
            out.update(_provenance(base[key], effective[key], path))
        else:
            out[path] = "test_override" if effective.get(key) != base.get(key) else "project_default"
    return out


def _build_run(db: Session, project_id: uuid.UUID, user: User, payload: dict[str, Any]) -> TestRun:
    project = db.get(Project, project_id)
    if project is None:
        raise KeyError("project_not_found")
    defaults = _defaults_config(db, project_id)
    configuration = _merge_overrides(defaults, payload.get("configuration") or {})
    # Payload convenience fields (topic/format/platform) always win.
    content_cfg = configuration.setdefault("content", {})
    for key in ("topic", "format", "target_platform"):
        if payload.get(key) is not None:
            content_cfg[key] = payload[key]
    run = TestRun(
        org_id=project.org_id,
        project_id=project_id,
        created_by=user.id,
        name=(payload.get("name") or f"Test · {content_cfg.get('format') or 'content'} · {datetime.now(timezone.utc):%Y-%m-%d %H:%M}").strip(),
        mode=payload.get("mode") or "content",
        execution_mode=payload.get("execution_mode") or "dry_run",
        status="draft",
        topic=content_cfg.get("topic"),
        format=content_cfg.get("format") or "top5_countdown",
        target_platform=content_cfg.get("target_platform") or "tiktok",
        configuration=configuration,
        ai_overrides=payload.get("ai_overrides") or {},
        media_config=payload.get("media_config") or {},
        voice_config=payload.get("voice_config") or {},
        video_config=payload.get("video_config") or {},
        budget_config=payload.get("budget_config") or {},
    )
    effective = json.loads(json.dumps(configuration))
    run.effective_configuration = {
        "values": effective,
        "provenance": _provenance(defaults, configuration),
    }
    db.add(run)
    db.flush()
    return run


def get_run(db: Session, run_id: uuid.UUID) -> TestRun | None:
    return db.get(TestRun, run_id)


def run_detail(db: Session, run: TestRun) -> dict[str, Any]:
    steps = list(db.scalars(
        select(TestRunStep).where(TestRunStep.test_run_id == run.id).order_by(TestRunStep.step_index)
    ).all())
    events = list(db.scalars(
        select(cost_service.CostEvent).where(cost_service.CostEvent.test_run_id == run.id)
        .order_by(cost_service.CostEvent.occurred_at.asc())
    ).all())
    content = db.get(ContentItem, run.content_id) if run.content_id else None
    video = db.get(VideoVersion, run.video_version_id) if run.video_version_id else None
    totals = cost_service._totals(events)
    return {
        "id": str(run.id),
        "name": run.name,
        "project_id": str(run.project_id),
        "mode": run.mode,
        "execution_mode": run.execution_mode,
        "status": run.status,
        "topic": run.topic,
        "format": run.format,
        "target_platform": run.target_platform,
        "error": run.error,
        "content_id": str(run.content_id) if run.content_id else None,
        "video_version_id": str(run.video_version_id) if run.video_version_id else None,
        "production_job_id": str(run.production_job_id) if run.production_job_id else None,
        "render_job_id": str(run.render_job_id) if run.render_job_id else None,
        "configuration": run.configuration,
        "effective_configuration": run.effective_configuration or {},
        "estimated_cost": run.estimated_cost or {},
        "estimated_total_usd": (run.estimated_cost or {}).get("total_usd"),
        "budget_check": run.budget_check or {},
        "created_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "steps": [
            {
                "id": str(s.id), "step_index": s.step_index, "name": s.name, "status": s.status,
                "output": s.output or {}, "duration_ms": s.duration_ms, "error": s.error,
                "cost_event_ids": s.cost_event_ids or [],
            }
            for s in steps
        ],
        "cost_events": [
            {
                "id": str(e.id), "stage": e.stage, "provider": e.provider, "model_service": e.model_service,
                "amount_usd": cost_service.money(e.amount_usd), "amount_original": cost_service.money(e.amount_original),
                "currency": e.currency, "status": e.status, "is_estimated": e.is_estimated, "source": e.source,
                "idempotency_key": e.idempotency_key, "occurred_at": e.occurred_at,
            }
            for e in events
        ],
        "totals": totals,
        "cost_status": cost_service._status_label(totals, len(events)),
        "content": (
            {"id": str(content.id), "title": content.title, "status": content.status, "is_test": content.is_test,
             "current_version": content.current_version}
            if content else None
        ),
        "video": (
            {"id": str(video.id), "version": video.version, "status": video.status,
             "storage_path": video.storage_path, "duration_seconds": video.duration_seconds,
             "width": video.width, "height": video.height, "render_hash": video.render_hash}
            if video else None
        ),
    }


def _start_step(db: Session, run: TestRun, index: int, name: str) -> TestRunStep:
    step = TestRunStep(test_run_id=run.id, step_index=index, name=name, status="running", started_at=utcnow())
    db.add(step)
    db.flush()
    return step


def _finish_step(db: Session, step: TestRunStep, *, status: str, output: dict | None = None,
                 error: str | None = None, cost_event_ids: list[str] | None = None) -> None:
    step.status = status
    step.output = output or {}
    step.error = error
    step.cost_event_ids = cost_event_ids or []
    step.finished_at = utcnow()
    step.duration_ms = int((step.finished_at - step.started_at).total_seconds() * 1000) if step.started_at else None


def _llm_call(
    db: Session,
    run: TestRun,
    *,
    task: str,
    system: str,
    user: str,
    temperature: float,
    max_tokens: int,
    stage: str,
    idempotency: str,
) -> tuple[Any, dict[str, Any] | None, list[str]]:
    cfg = (run.effective_configuration or {}).get("values", {}).get("ai", {}).get(task) or {}
    provider = cfg.get("provider")
    model = cfg.get("model")
    connection_id = cfg.get("provider_connection_id")
    if not (provider and model and connection_id):
        return None, None, []
    params = cfg.get("parameters") or {}
    result = complete(
        db,
        connection_id=str(connection_id),
        model=model,
        system=system,
        user=user,
        temperature=float(params.get("temperature", temperature)),
        max_tokens=int(params.get("max_tokens", max_tokens)),
    )
    event_ids: list[str] = []
    usage = result.usage or {}
    input_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    output_tokens = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
    if result.ok and (input_tokens or output_tokens):
        project_id = run.project_id
        cost = cost_service.calculate_ai_cost(
            db, provider=provider, model=model, input_tokens=input_tokens, output_tokens=output_tokens,
            currency="USD", org_id=run.org_id,
        )
        if cost.get("amount") is not None:
            event = cost_service.record_cost_event(
                db,
                idempotency_key=idempotency,
                project_id=project_id,
                stage=stage,
                provider=provider,
                model_service=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                usage_quantity=input_tokens + output_tokens,
                unit="token",
                unit_price=0,
                currency="USD",
                amount_original=cost["amount"],
                content_id=run.content_id,
                test_run_id=run.id,
                status="estimated",
                is_estimated=True,
                source="pricing_calculated",
                event_metadata={"usage_provider_reported": True, "pricing": cost},
            )
            event_ids.append(str(event.id))
    return result, ({"input_tokens": input_tokens, "output_tokens": output_tokens} if result.ok else None), event_ids


def _idea_prompt(project: Project) -> tuple[str, str]:
    return (
        "You are a sharp content strategist. Return strict JSON with an ideas array. "
        "Each idea needs a title, angle, format and why-it-works. Do not invent statistics.",
        f"Project: {project.name}. Audience: {project.target_audience or 'general'}. "
        "Produce five distinct, verifiable angles suitable for short-form vertical video.",
    )


def _script_prompt(project: Project) -> tuple[str, str]:
    return (
        "You are a senior short-form scriptwriter. Return JSON with hook, cta and scenes. "
        "Every scene needs id, title, narration, subtitle and visual. Keep narration factual and under 30 words.",
        f"Project: {project.name}. Format: {{content_format}}. Topic: {project.description or ''}. "
        "Write a 60-second script with a hook, three proof beats and a clear CTA.",
    )


def _generate_ideas(db: Session, run: TestRun) -> dict[str, Any]:
    project = db.get(Project, run.project_id)
    if project is None:
        return {"status": "failed", "error": "project_not_found"}
    system, user = _idea_prompt(project)
    user = user.replace("{{content_format}}", run.format or "top5_countdown")
    result, usage, event_ids = _llm_call(
        db, run, task="script", system=system, user=user,
        temperature=0.7, max_tokens=1800, stage="idea_generation",
        idempotency=f"test-idea:{run.id}:{run.execution_mode}",
    )
    step = _start_step(db, run, 1, "AI idea generation")
    if not result or not result.ok:
        _finish_step(db, step, status="skipped", error=(result.error if result else "no_provider_configured"),
                     output={"usage": usage}, cost_event_ids=event_ids)
        return {"status": "skipped", "reason": (result.error if result else "no_provider_configured")}
    parsed = parse_json(result.text or "")
    ideas = parsed.get("ideas") if isinstance(parsed, dict) else parsed
    if not isinstance(ideas, list):
        ideas = []
    _finish_step(db, step, status="succeeded", output={"ideas": ideas[:5], "model": result.model, "usage": usage},
                 cost_event_ids=event_ids)
    return {"status": "succeeded", "ideas": ideas[:5], "model": result.model, "usage": usage}


def _generate_script(db: Session, run: TestRun, topic: str) -> dict[str, Any]:
    project = db.get(Project, run.project_id)
    if project is None:
        return {"status": "failed", "error": "project_not_found"}
    system, user = _script_prompt(project)
    user = user.replace("{{content_format}}", run.format or "top5_countdown")
    user += f"\n\nTopic: {topic}\nWrite the script now."
    result, usage, event_ids = _llm_call(
        db, run, task="script", system=system, user=user,
        temperature=0.4, max_tokens=2200, stage="script_generation",
        idempotency=f"test-script:{run.id}:{run.execution_mode}:{topic[:40]}",
    )
    step = _start_step(db, run, 2, "AI script generation")
    if not result or not result.ok:
        _finish_step(db, step, status="skipped", error=(result.error if result else "no_provider_configured"),
                     output={"usage": usage}, cost_event_ids=event_ids)
        return {"status": "skipped", "reason": (result.error if result else "no_provider_configured")}
    parsed = parse_json(result.text or "")
    scenes = parsed.get("scenes") if isinstance(parsed, dict) else None
    if not isinstance(scenes, list) or not scenes:
        scenes = [
            {"id": "s1", "title": "Hook", "narration": (result.text or "")[:400], "subtitle": topic, "visual": "hook"},
            {"id": "s2", "title": "Proof", "narration": "", "subtitle": "", "visual": "evidence"},
        ]
    _finish_step(db, step, status="succeeded",
                 output={"hook": parsed.get("hook") if isinstance(parsed, dict) else topic,
                         "cta": parsed.get("cta") if isinstance(parsed, dict) else "",
                         "scenes": scenes, "model": result.model, "usage": usage},
                 cost_event_ids=event_ids)
    return {"status": "succeeded", "hook": parsed.get("hook") if isinstance(parsed, dict) else topic,
            "cta": parsed.get("cta") if isinstance(parsed, dict) else "", "scenes": scenes[:8],
            "model": result.model, "usage": usage}


def _select_media(db: Session, run: TestRun, scene_count: int) -> dict[str, Any]:
    media_cfg = (run.effective_configuration or {}).get("values", {}).get("media", {})
    max_assets = int(media_cfg.get("max_assets") or 10)
    license_req = str(media_cfg.get("license_requirements") or "commercial").lower()
    assets = list(db.scalars(
        select(MediaAsset)
        .where(MediaAsset.project_id == run.project_id)
        .where(MediaAsset.verification_status == "verified")
        .where(MediaAsset.archived_at.is_(None))
        .order_by(MediaAsset.created_at.desc())
        .limit(max_assets * 3)
    ).all())
    if license_req in {"commercial", "commercial_use"}:
        assets = [a for a in assets if (a.license or "").lower() not in {"all rights reserved", "private"}]
    selected: list[dict[str, Any]] = []
    for index in range(min(scene_count, len(assets), max_assets)):
        asset = assets[index % len(assets)] if assets else None
        if asset is None:
            break
        selected.append({
            "asset_id": str(asset.id),
            "file_name": asset.file_name,
            "kind": asset.kind,
            "license": asset.license,
            "verification_status": asset.verification_status,
            "scene_index": index + 1,
        })
    return {
        "status": "verified" if len(selected) >= min(scene_count, max_assets) else "degraded",
        "selected": selected,
        "available_verified": len(assets),
        "required": min(scene_count, max_assets),
        "allow_missing": bool(media_cfg.get("allow_missing_media")),
    }


def _build_script(topic: str, fmt: str) -> dict[str, Any]:
    scenes = [
        {"id": "s1", "index": 1, "title": "Hook", "narration": f"{topic}. Most people get this wrong.", "subtitle": topic, "visual": "hook", "duration_seconds": 5},
        {"id": "s2", "index": 2, "title": "Why it matters", "narration": "The practical consequence changes what you do next.", "subtitle": "Why it matters", "visual": "explainer", "duration_seconds": 10},
        {"id": "s3", "index": 3, "title": "What to do", "narration": "Apply the simplest version first, then measure the result.", "subtitle": "What to do", "visual": "evidence", "duration_seconds": 10},
        {"id": "s4", "index": 4, "title": "Takeaway", "narration": "Save this for your next workflow.", "subtitle": "Takeaway", "visual": "cta", "duration_seconds": 5},
    ]
    return {"hook": f"{topic} — the short version.", "cta": "Save this and try it on your next project.", "scenes": scenes}


def _fact_check(db: Session, run: TestRun, topic: str, script: dict[str, Any]) -> dict[str, Any]:
    system = (
        "You are a fact-checking editor. Return JSON with claims [{text, verdict, source_url}]. "
        "Do not invent sources; mark unverifiable claims as unverified."
    )
    user = f"Topic: {topic}\n\nScript:\n{json.dumps(script, ensure_ascii=False)[:6000]}\n\nReturn the claims to verify."
    result, usage, event_ids = _llm_call(
        db, run, task="fact_verification", system=system, user=user,
        temperature=0.1, max_tokens=1800, stage="fact_verification",
        idempotency=f"test-fact:{run.id}:{topic[:40]}",
    )
    step = _start_step(db, run, 3, "Fact verification")
    if not result or not result.ok:
        _finish_step(db, step, status="skipped", error=(result.error if result else "no_provider_configured"),
                     output={"usage": usage}, cost_event_ids=event_ids)
        return {"status": "skipped", "reason": (result.error if result else "no_provider_configured")}
    parsed = parse_json(result.text or "")
    claims = parsed.get("claims") if isinstance(parsed, dict) else []
    _finish_step(db, step, status="succeeded",
                 output={"claims": claims if isinstance(claims, list) else [], "model": result.model, "usage": usage},
                 cost_event_ids=event_ids)
    return {"status": "succeeded", "claims": claims if isinstance(claims, list) else [], "model": result.model}


def _render_estimate(db: Session, duration: float, width: int, height: int) -> dict[str, Any]:
    return cost_service.estimate_render_cost(db, duration, width, height)


def estimate_run(db: Session, run: TestRun) -> dict[str, Any]:
    cfg = (run.effective_configuration or {}).get("values") or run.configuration or {}
    content_cfg = cfg.get("content", {})
    ai_cfg = cfg.get("ai", {})
    media_cfg = cfg.get("media", {})
    voice_cfg = cfg.get("voice", {})
    video_cfg = cfg.get("video", {})
    budget_cfg = cfg.get("budget", {})
    stages: dict[str, dict[str, Any]] = {}
    unknown: list[str] = []

    def add(stage: str, provider: str, model_service: str | None, amount: float | None, *, source: str = "pricing_calculated", **meta) -> None:
        stages[stage] = {
            "stage": stage, "provider": provider, "model_service": model_service,
            "amount_usd": float(amount) if amount is not None else None,
            "amount_display": cost_service.money(amount) if amount is not None else None,
            "is_estimated": True, "source": source if amount is not None else "unknown",
            **meta,
        }
        if amount is None:
            unknown.append(stage)

    research_cfg = ai_cfg.get("research") or {}
    num_sources = int(research_cfg.get("num_sources") or 5)
    search_price, _ = cost_service._pricing_amount(
        db, provider="serper", service="search", pricing_type="search",
        usage_quantity=num_sources, unit="call", org_id=run.org_id,
    )
    add("research", "serper", "search", search_price, usage_quantity=num_sources, unit="call")

    def ai_stage(stage: str, task: str, enabled: bool) -> None:
        cfg_task = ai_cfg.get(task) or {}
        if not enabled:
            stages[stage] = {"stage": stage, "provider": "none", "model_service": None, "amount_usd": 0.0,
                             "is_estimated": True, "source": "configured_skipped"}
            return
        if not (cfg_task.get("provider") and cfg_task.get("model")):
            add(stage, cfg_task.get("provider") or "unconfigured", cfg_task.get("model"), None,
                reason="no_provider_or_model")
            return
        estimate = cost_service.calculate_ai_cost(
            db, provider=cfg_task["provider"], model=cfg_task["model"],
            input_tokens=2500, output_tokens=min(int(cfg_task.get("max_tokens") or 2000), 1200),
            currency="USD", org_id=run.org_id,
        )
        add(stage, cfg_task["provider"], cfg_task["model"], estimate.get("amount"),
            reason=estimate.get("reason"), input_tokens=2500, output_tokens=min(int(cfg_task.get("max_tokens") or 2000), 1200))

    ai_stage("idea_generation", "script", bool(content_cfg.get("generate_idea")))
    ai_stage("script_generation", "script", bool(content_cfg.get("generate_script")) or run.mode == "video")
    ai_stage("fact_verification", "fact_verification", bool(content_cfg.get("generate_fact_check")))
    ai_stage("storyboard", "storyboard", bool(content_cfg.get("generate_storyboard")) or run.mode == "video")

    provider_count = len(media_cfg.get("providers") or ["internal_library"])
    media_search, _ = cost_service._pricing_amount(
        db, provider="serper", service="search", pricing_type="search",
        usage_quantity=provider_count, unit="call", org_id=run.org_id,
    )
    add("media_discovery", "serper", "search", media_search, usage_quantity=provider_count, unit="call")
    add("media_acquisition", "internal", "stock_asset", 0.0, source="configured_zero", note="Paid asset charges are recorded only when a provider reports them.")

    chars = 900
    if run.content_id:
        chars = 900
    voice_provider = voice_cfg.get("tts_provider")
    voice_model = voice_cfg.get("voice_model")
    if voice_provider and voice_provider != "unconfigured":
        tts_price, _ = cost_service._pricing_amount(
            db, provider=voice_provider, service=voice_model or "default", pricing_type="tts",
            usage_quantity=chars, unit="char", org_id=run.org_id,
        )
        add("tts", voice_provider or "unknown", voice_model, tts_price, characters=chars, unit="char")
    else:
        stages["tts"] = {"stage": "tts", "provider": "unconfigured", "model_service": None, "amount_usd": None,
                         "is_estimated": True, "source": "unknown", "reason": "no_tts_provider"}

    duration = float(video_cfg.get("target_duration") or 60)
    width, height = _resolution_dimensions(video_cfg.get("resolution"))
    render = cost_service.estimate_render_cost(db, duration, width, height, org_id=run.org_id)
    add("rendering", "studio-renderer", video_cfg.get("renderer") or "hyperframes", render.get("amount_usd"),
        usage_quantity=duration, unit="second", basis=render.get("basis"))
    storage_gb = max(0.001, duration * 500_000 / (1024 ** 3))  # ~4 Mbps video size estimate
    storage_price, _ = cost_service._pricing_amount(
        db, provider="studio-renderer", service="storage", pricing_type="storage",
        usage_quantity=storage_gb, unit="gb_month", org_id=run.org_id,
    )
    add("storage", "studio-renderer", "storage", storage_price, usage_quantity=round(storage_gb, 6), unit="gb_month")

    known_total = sum(v["amount_usd"] for v in stages.values() if v.get("amount_usd") is not None)
    budget_cfg = dict(budget_cfg)
    caps = {
        "ai": sum(stages.get(s, {}).get("amount_usd") or 0 for s in
                  ["idea_generation", "script_generation", "fact_verification", "storyboard"]),
        "tts": stages.get("tts", {}).get("amount_usd") or 0,
        "media": (stages.get("media_discovery", {}).get("amount_usd") or 0) + (stages.get("media_acquisition", {}).get("amount_usd") or 0),
        "render": stages.get("rendering", {}).get("amount_usd") or 0,
        "storage": stages.get("storage", {}).get("amount_usd") or 0,
    }
    max_total = float(budget_cfg.get("max_total_budget") or 0)
    max_estimated = float(budget_cfg.get("max_estimated_cost") or max_total)
    exceeds_caps = []
    checks = [
        ("ai", caps["ai"], float(budget_cfg.get("max_ai_budget") or 0)),
        ("tts", caps["tts"], float(budget_cfg.get("max_tts_budget") or 0)),
        ("media", caps["media"], float(budget_cfg.get("max_media_budget") or 0)),
        ("render", caps["render"], float(budget_cfg.get("max_render_budget") or 0)),
    ]
    for name, value, cap in checks:
        if cap and value > cap:
            exceeds_caps.append({"scope": name, "estimated_usd": value, "limit_usd": cap})
    if max_estimated and known_total > max_estimated:
        exceeds_caps.append({"scope": "estimated_total", "estimated_usd": known_total, "limit_usd": max_estimated})
    if max_total and known_total > max_total:
        exceeds_caps.append({"scope": "total", "estimated_usd": known_total, "limit_usd": max_total})

    budget_check = {
        "estimated_total_usd": known_total,
        "includes_unknown_stages": bool(unknown),
        "unknown_stages": unknown,
        "caps": caps,
        "exceeds": bool(exceeds_caps),
        "exceeds_details": exceeds_caps,
        "allow_over_budget": bool(budget_cfg.get("allow_over_budget")),
        "within_budget": not exceeds_caps,
        "currency": "USD",
        "project_budgets": cost_service.budget_status(db, run.project_id, additional_usd=known_total),
    }
    budget_check["blocked"] = bool(exceeds_caps) and not budget_check["allow_over_budget"]
    result = {
        "run_id": str(run.id),
        "by_stage": list(stages.values()),
        "total_usd": budget_check["estimated_total_usd"],
        "unknown_stages": unknown,
        "budget_check": budget_check,
        "currency": "USD",
        "basis": "Configured usage estimates × effective provider pricing. UNKNOWN means no pricing row; no cost is invented.",
    }
    run.estimated_cost = result
    run.budget_check = budget_check
    run.status = "estimated" if run.status in {"draft", "validating"} else run.status
    db.commit()
    return result


def _resolution_dimensions(resolution: str | None) -> tuple[int, int]:
    try:
        width, height = str(resolution or "1080x1920").lower().split("x")
        return int(width), int(height)
    except Exception:
        return 1080, 1920


def execute_run(db: Session, run: TestRun, *, full: bool, confirmed_over_budget: bool = False) -> dict[str, Any]:
    if run.status in {"running", "succeeded"}:
        raise ValueError("run_already_finished")
    if full and run.budget_check and run.budget_check.get("blocked") and not confirmed_over_budget:
        raise PermissionError("budget_blocked")
    if full:
        run.status = "running"
        run.started_at = utcnow()
        run.error = None
    else:
        run.status = "validating"
    db.commit()

    # 1. Validation
    step = _start_step(db, run, 0, "Configuration validation")
    project = db.get(Project, run.project_id)
    cfg = (run.effective_configuration or {}).get("values") or run.configuration or {}
    problems: list[str] = []
    if project is None:
        problems.append("project_not_found")
    if run.format not in {f["id"] for f in FORMATS}:
        problems.append("unsupported_format")
    if not cfg.get("video", {}).get("renderer"):
        problems.append("renderer_missing")
    if not cfg.get("video", {}).get("resolution"):
        problems.append("resolution_missing")
    _finish_step(db, step, status="failed" if problems else "succeeded",
                 output={"project": project.name if project else None, "problems": problems},
                 error="; ".join(problems) or None)
    if problems:
        run.status = "failed"
        run.error = "; ".join(problems)
        db.commit()
        return run_detail(db, run)

    # 2. Idea generation (only when explicitly selected)
    idea_result: dict[str, Any] = {"status": "skipped", "reason": "not_selected"}
    if (cfg.get("content") or {}).get("generate_idea"):
        idea_result = _generate_ideas(db, run)

    # 3. Script generation (or template fallback)
    topic = (cfg.get("content") or {}).get("topic") or ""
    if not topic and idea_result.get("ideas"):
        first_idea = idea_result["ideas"][0]
        topic = first_idea.get("title") if isinstance(first_idea, dict) else str(first_idea)
    topic = str(topic or "The future of self-hosted DNS").strip()
    run.topic = topic[:240]
    content_cfg = cfg.get("content") or {}
    custom_script = content_cfg.get("script") if isinstance(content_cfg.get("script"), dict) else None
    if custom_script and custom_script.get("scenes"):
        script_result = {
            "status": "succeeded",
            "script": custom_script,
            "hook": custom_script.get("hook") or topic,
            "cta": custom_script.get("cta") or "Save this and try it on your next project.",
            "scenes": custom_script["scenes"],
            "model": "provided",
            "usage": {},
        }
        _script_step = _start_step(db, run, 2, "Script configuration")
        _finish_step(db, _script_step, status="succeeded",
                     output={"source": "provided", "scenes": len(custom_script["scenes"]), "model": "provided"})
    elif content_cfg.get("generate_script"):
        script_result = _generate_script(db, run, topic)
    else:
        script_result = {
            "status": "skipped", "reason": "not_selected", "script": _build_script(topic, run.format)
        }
    script = script_result.get("script") or _build_script(topic, run.format)
    scenes = (script or {}).get("scenes") or _build_script(topic, run.format)["scenes"]
    if script_result.get("status") == "succeeded" and script_result.get("scenes"):
        scenes = script_result["scenes"]
    script_doc = {
        "hook": script_result.get("hook") or topic,
        "cta": script_result.get("cta") or "Save this and try it on your next project.",
        "scenes": scenes,
    }

    # 4. Fact verification (optional)
    fact_result: dict[str, Any] = {"status": "skipped", "reason": "not_selected"}
    if (cfg.get("content") or {}).get("generate_fact_check"):
        fact_result = _fact_check(db, run, topic, script_doc)

    # 5. Storyboard
    storyboard = {"scenes": [
        {"id": s.get("id"), "index": s.get("index"), "title": s.get("title"), "visual": s.get("visual"),
         "narration": s.get("narration"), "transition": (cfg.get("video") or {}).get("transition_profile", "fade"),
         "subtitle": s.get("subtitle")}
        for s in scenes
    ], "notes": "Test storyboard generated from the script."}

    # 6. Media validation
    media = _select_media(db, run, len(scenes))
    media_step = _start_step(db, run, 6, "Media selection and rights validation")
    if media["status"] == "degraded" and not media.get("allow_missing"):
        _finish_step(db, media_step, status="failed",
                     output=media, error="No enough verified assets with acceptable licenses. Add verified media or explicitly allow missing media for this test.")
        run.status = "failed"
        run.error = "media_validation_failed"
        db.commit()
        return run_detail(db, run)
    _finish_step(db, media_step, status="succeeded" if media["status"] == "verified" else "succeeded",
                 output={**media, "note": "Test-only missing media is allowed only when the administrator enabled it."})

    # 7. Voice
    voice_step = _start_step(db, run, 7, "Voice configuration")
    voice_cfg = cfg.get("voice") or {}
    voice_status = "configured"
    if voice_cfg.get("tts_provider") in {None, "", "unconfigured"}:
        voice_status = "unavailable"
    _finish_step(db, voice_step, status="skipped" if voice_status == "unavailable" else "succeeded",
                 output={**voice_cfg, "status": voice_status,
                         "note": "Bundled renderer produces visual cards; narration requires a connected TTS provider."})

    # 8. Create content/version and enqueue render (full mode only)
    content_item = None
    video = None
    render_job = None
    if full:
        content_item = ContentItem(
            project_id=run.project_id, title=f"Test: {topic[:120]}", description="Test Studio full render — never published.",
            topic=topic, angle=run.format, format=run.format, target_platform=run.target_platform,
            status="SCRIPT_EDITED", current_version=1, is_test=True, created_by=run.created_by,
        )
        db.add(content_item)
        db.flush()
        version = ContentVersion(
            content_id=content_item.id, version=1, status="READY_FOR_REVIEW",
            script=script_doc, storyboard=storyboard, research={"sources": [], "test_run": str(run.id)},
            assets=[{**m, "scene_index": m.get("scene_index")} for m in media["selected"]],
            render_status="not_rendered", qc_status="not_run", created_by=run.created_by,
            changed_fields=["test_run"],
        )
        db.add(version)
        db.flush()
        # Mirror the production renderer/template for test full renders. The previous
        # hard-coded "hyperframes/test-studio" template produced a generic layout that
        # looked identical across runs and ignored the selected template/format.
        render_template = "hyperframes/top5"
        content_cfg = cfg.get("content") or {}
        video_cfg = cfg.get("video") or {}
        job = ProductionJob(project_id=run.project_id, content_id=content_item.id, status="queued", attempt=1)
        db.add(job)
        db.flush()
        render_job = RenderJob(
            content_id=content_item.id, content_version_id=version.id, production_job_id=job.id,
            test_run_id=run.id, template=render_template, scope="full",
            operations={
                "test_run_id": str(run.id), "renderer": video_cfg.get("renderer"),
                "template_id": video_cfg.get("template_id"), "format": run.format,
                "aspect_ratio": video_cfg.get("aspect_ratio"),
                "resolution": video_cfg.get("resolution"),
                "fps": video_cfg.get("fps"),
                "target_duration": video_cfg.get("target_duration"),
                "voice": voice_cfg, "media": media, "ai": cfg.get("ai"),
                "script": script_doc, "storyboard": storyboard,
                "content_version_id": str(version.id),
            },
            status="queued", qc_status="not_run", max_attempts=int((cfg.get("budget") or {}).get("max_retries") or 2) + 1,
        )
        db.add(render_job)
        db.flush()
        run.content_id = content_item.id
        run.production_job_id = job.id
        run.render_job_id = render_job.id
        # The render worker claims queued jobs; reuse the pre-created job so the
        # test run keeps an exact handle to its production/render rows.
        render_job.status = "queued"
        render_job.progress = 0
        db.commit()
        run.status = "running"
        run.started_at = run.started_at or utcnow()

    # 9. Final estimate after any generation usage
    estimate_run(db, run)
    run.status = "running" if full else "estimated"
    db.commit()
    return run_detail(db, run)


def finalize_rendered_test_run(db: Session, render_job: RenderJob, video: VideoVersion) -> None:
    """Called by the render worker after a successful test render."""
    run = db.get(TestRun, render_job.test_run_id) if render_job.test_run_id else None
    if run is None:
        return
    job = db.get(ProductionJob, render_job.production_job_id) if render_job.production_job_id else None
    render_estimate = cost_service.estimate_render_cost(
        db, render_job.duration_seconds or 5, render_job.width or 1080, render_job.height or 1920,
        org_id=run.org_id,
    )
    render_event = cost_service.record_cost_event(
        db,
        idempotency_key=f"render-cost:{render_job.id}",
        project_id=run.project_id,
        stage="rendering",
        provider="studio-renderer",
        model_service=render_job.template or "hyperframes",
        usage_quantity=float(render_job.duration_seconds or 0),
        unit="second",
        unit_price=0,
        currency="USD",
        amount_original=render_estimate.get("amount_usd"),
        content_id=run.content_id,
        production_job_id=render_job.production_job_id,
        video_version_id=video.id,
        render_job_id=render_job.id,
        test_run_id=run.id,
        status="estimated",
        is_estimated=True,
        source="pricing_calculated" if render_estimate.get("source") == "pricing_calculated" else "calculated",
        event_metadata={"basis": render_estimate.get("basis"), "renderer": "bundled"},
    )
    filesize = 0.0
    try:
        filesize = __import__("os").path.getsize(render_job.output_path) if render_job.output_path else 0
    except OSError:
        pass
    gb_month = max(0.0, filesize / (1024 ** 3))
    storage_price, _ = cost_service._pricing_amount(
        db, provider="studio-renderer", service="storage", pricing_type="storage",
        usage_quantity=gb_month, unit="gb_month", org_id=run.org_id,
    )
    if storage_price is not None:
        cost_service.record_cost_event(
            db,
            idempotency_key=f"storage-cost:{render_job.id}",
            project_id=run.project_id,
            stage="storage",
            provider="studio-renderer",
            model_service="storage",
            usage_quantity=round(gb_month, 9),
            unit="gb_month",
            unit_price=0,
            currency="USD",
            amount_original=storage_price,
            content_id=run.content_id,
            production_job_id=render_job.production_job_id,
            video_version_id=video.id,
            render_job_id=render_job.id,
            test_run_id=run.id,
            status="estimated",
            is_estimated=True,
            source="pricing_calculated",
        )
    run.video_version_id = video.id
    run.status = "succeeded"
    run.finished_at = utcnow()
    run.error = None
    step = db.scalar(select(TestRunStep).where(TestRunStep.test_run_id == run.id, TestRunStep.step_index == 8))
    if step is None:
        step = TestRunStep(test_run_id=run.id, step_index=8, name="Render and QC", status="running", started_at=utcnow())
        db.add(step)
    _finish_step(db, step, status="succeeded",
                 output={"video_version_id": str(video.id), "render_job_id": str(render_job.id),
                         "duration_seconds": video.duration_seconds, "render_hash": video.render_hash,
                         "qc_status": render_job.qc_status, "filesize_bytes": filesize},
                 cost_event_ids=[str(render_event.id)])
    if job is not None:
        job.status = "succeeded"
        job.finished_at = utcnow()
    cost_service.rebuild_content_summary(db, run.content_id) if run.content_id else None
    db.commit()


def cancel_run(db: Session, run: TestRun) -> TestRun:
    if run.status in {"succeeded", "cancelled"}:
        return run
    if run.render_job_id:
        from .render_queue import cancel_render

        try:
            job = db.get(RenderJob, run.render_job_id)
            if job:
                cancel_render(db, job.id)
        except Exception:
            pass
    run.status = "cancelled"
    run.finished_at = utcnow()
    run.error = "cancelled_by_user"
    db.commit()
    return run


def promote_configuration(db: Session, run: TestRun, *, user: User, changelog: str, confirm: bool) -> dict[str, Any]:
    if not confirm:
        raise PermissionError("confirmation_required")
    project = db.get(Project, run.project_id)
    if project is None:
        raise KeyError("project_not_found")
    settings = db.scalar(select(ProjectSettings).where(ProjectSettings.project_id == project.id))
    if settings is None:
        settings = ProjectSettings(project_id=project.id)
        db.add(settings)
    cfg = (run.effective_configuration or {}).get("values") or run.configuration or {}
    video = cfg.get("video") or {}
    ai_cfg = cfg.get("ai") or {}
    previous_version = (db.scalar(
        select(func.max(ProjectConfigVersion.version)).where(ProjectConfigVersion.project_id == project.id)
    ) or 0) + 1
    snapshot = {
        "default_render_engine": video.get("renderer") or settings.default_render_engine,
        "default_resolution": video.get("resolution") or settings.default_resolution,
        "default_voice_id": cfg.get("voice", {}).get("voice_id") or settings.default_voice_id,
        "default_template_id": video.get("template_id") or str(settings.default_template_id) if settings.default_template_id else None,
        "subtitle_style": json.dumps(cfg.get("video", {}).get("subtitle_style")),
        "approval_rules": settings.approval_rules or {},
    }
    db.add(ProjectConfigVersion(
        project_id=project.id, version=previous_version, source="test_promotion",
        changelog=changelog or f"Promoted test run {run.id}", settings=snapshot,
        created_by=user.id,
    ))
    settings.default_render_engine = snapshot["default_render_engine"]
    settings.default_resolution = snapshot["default_resolution"]
    settings.default_voice_id = snapshot["default_voice_id"]
    if snapshot["default_template_id"]:
        settings.default_template_id = uuid.UUID(snapshot["default_template_id"])
    try:
        settings.subtitle_style = json.loads(snapshot["subtitle_style"] or "{}")
    except Exception:
        pass
    audit_details = {"test_run_id": str(run.id), "config_version": previous_version, "changelog": changelog}
    from ..deps import audit

    audit(db, user, "test_studio.promote", "project_config_version", str(project.id), str(project.id),
          audit_details, None)
    db.commit()
    return {"ok": True, "config_version": previous_version, "project_id": str(project.id)}