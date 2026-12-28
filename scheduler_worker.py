"""Scheduled-content worker.

Polls ContentItem.scheduled_at, enqueues renders for due content, and queues
publishing for approved videos with a default assigned account. Safe to run
multiple times; jobs are de-duplicated by active render/publishing rows.
"""
from __future__ import annotations

import os
import signal
import time

from app.db import SessionLocal
from app.services.scheduler import process_due_content


def run_once() -> bool:
    db = SessionLocal()
    try:
        result = process_due_content(db, limit=25)
        print(f"scheduler: {result}", flush=True)
        return True
    finally:
        db.close()


def main() -> None:
    interval = int(os.environ.get("SCHEDULER_INTERVAL_SECONDS", "60"))
    stop = False

    def _stop(_signum, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    print(f"scheduler worker started (interval={interval}s)", flush=True)
    while not stop:
        try:
            run_once()
        except Exception as exc:  # noqa: BLE001
            print(f"scheduler error: {exc}", flush=True)
        time.sleep(interval)
    print("scheduler worker stopped", flush=True)


if __name__ == "__main__":
    main()
