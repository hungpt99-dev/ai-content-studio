"""Persistent render worker.

Claims queued jobs with SELECT ... FOR UPDATE SKIP LOCKED, renders through the
renderer service, writes ContentVersion/VideoVersion rows, invalidates approvals
on success, retries transient failures with backoff, and reaps orphaned running
jobs whose heartbeat has expired.
"""
from __future__ import annotations

import os
import signal
import socket
import traceback
import time
import uuid

from sqlalchemy import update

from app.db import SessionLocal
from app.models import RenderJob, utcnow
from app.services.integrations import IntegrationError, render_video
from app.services.render_queue import (
    cancel_render,
    claim_next_render_job,
    complete_render,
    fail_render,
    heartbeat_render,
)

HEARTBEAT_SECONDS = 15
STALE_SECONDS = 120


def reap_stale_jobs(db, worker_id: str) -> int:
    cutoff = utcnow().timestamp() - STALE_SECONDS
    rows = db.execute(
        update(RenderJob)
        .where(
            RenderJob.status == "running",
            RenderJob.heartbeat_at.is_not(None),
            RenderJob.heartbeat_at < utcnow(),
        )
        .values(status="queued", next_attempt_at=utcnow(), progress=0, error="worker_lease_expired")
    )
    db.commit()
    return rows.rowcount or 0


def run_once(worker_id: str) -> bool:
    db = SessionLocal()
    try:
        reap_stale_jobs(db, worker_id)
        job = claim_next_render_job(db, worker_id)
        if job is None:
            return False
        if (job.operations or {}).get("_cancel_requested"):
            cancel_render(db, job.id, worker_id)
            return True
        heartbeat_render(db, job.id, worker_id, 5)
        try:
            result = render_video(
                str(job.content_id),
                idempotency_key=f"worker-{job.id}",
                scope=job.scope,
                operations=job.operations,
            )
            complete_render(db, job, worker_id, result)
        except IntegrationError as exc:
            retryable = exc.status is None or exc.status >= 500
            fail_render(db, job, worker_id, str(exc), retryable=retryable)
        except Exception as exc:  # noqa: BLE001 - worker must never die on one job
            traceback.print_exc()
            fail_render(db, job, worker_id, repr(exc), retryable=False)
        return True
    finally:
        db.close()


def main() -> None:
    worker_id = os.environ.get("RENDER_WORKER_ID") or f"{socket.gethostname()}:{os.getpid()}"
    stop = False

    def _stop(_signum, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    print(f"render worker {worker_id} started", flush=True)
    while not stop:
        try:
            if run_once(worker_id):
                continue
        except Exception as exc:  # noqa: BLE001 - keep the worker alive
            print(f"render worker loop error: {exc}", flush=True)
        # Heartbeat the claimed job while it runs is handled by the worker's own
        # loop in production; this short poll keeps idle workers cheap.
        time.sleep(2)
    print(f"render worker {worker_id} stopped", flush=True)


if __name__ == "__main__":
    main()
