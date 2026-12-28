"""Cost estimation and recording.

These are planning estimates derived from render duration/resolution, not a
billing ledger. They are written to RenderJob so analytics can report trends.
"""
from __future__ import annotations

import os
from typing import Any

COST_PER_SECOND = float(os.environ.get("AI_STUDIO_COST_PER_SECOND", "0.00035"))
COST_PER_MEGAPIXEL_SECOND = float(os.environ.get("AI_STUDIO_COST_PER_MP_SECOND", "0.0000004"))


def estimate_render_cost(duration_seconds: float | None, width: int | None = None, height: int | None = None) -> dict[str, float]:
    seconds = max(0.0, float(duration_seconds or 0))
    mp = 0.0
    if width and height:
        mp = (int(width) * int(height)) / 1_000_000
    usd = seconds * COST_PER_SECOND + mp * seconds * COST_PER_MEGAPIXEL_SECOND
    return {"cost_usd": round(usd, 6), "cost_credits": round(usd / 0.01, 2),
            "basis": {"seconds": seconds, "megapixels": round(mp, 3),
                      "per_second": COST_PER_SECOND, "per_mp_second": COST_PER_MEGAPIXEL_SECOND}}


def record_cost(job, result: Any) -> dict[str, float]:
    cost = estimate_render_cost(result.duration_seconds, result.width, result.height)
    job.cost_usd = cost["cost_usd"]
    job.cost_credits = cost["cost_credits"]
    return cost