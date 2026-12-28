"""Publishing worker.

Processes queued/retrying PublishingJob rows on a short interval using the
registered adapters (mock/webhook). Live platform adapters are registered by
adding an adapter to app/services/publishing.py; credentials stay encrypted.
"""
from __future__ import annotations

import asyncio
import os
import signal
import time

from app.services.publishing import process_due_publishes


def main() -> None:
    interval = int(os.environ.get("PUBLISHING_INTERVAL_SECONDS", "30"))
    stop = False

    def _stop(_signum, _frame):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    print(f"publishing worker started (interval={interval}s)", flush=True)
    while not stop:
        try:
            result = asyncio.run(process_due_publishes(limit=25))
            print(f"publishing: {result}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"publishing error: {exc}", flush=True)
        time.sleep(interval)
    print("publishing worker stopped", flush=True)


if __name__ == "__main__":
    main()
