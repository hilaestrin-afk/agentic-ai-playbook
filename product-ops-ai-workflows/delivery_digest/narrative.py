"""
LLM step: takes pre-computed metrics + bottleneck data,
writes a short leadership narrative.
"""
from __future__ import annotations

import json
from datetime import date

from common import llm_client
from .models import DigestNarrative
from .metrics import WeekMetrics
from .bottlenecks import PrBottleneck, ReviewerLoad

_SYSTEM = """\
You are a Product Operations lead writing a weekly delivery digest for engineering leadership.
Your job is to write a concise, factual narrative based on the metrics and data you are given.

Rules:
- Use only the data provided. Do not invent numbers, issues, or PR titles.
- Include specific PR or issue links when they appear in the data.
- Write in plain prose, not bullet points.
- Be direct: flag real risks and decisions needed, not vague concerns.
- Keep each field to 1-3 sentences."""


def _stub() -> DigestNarrative:
    return DigestNarrative(
        what_moved="[dry-run] Stub: several PRs merged this week.",
        at_risk="[dry-run] Stub: some PRs are waiting on review.",
        needs_decision="[dry-run] Stub: no blocking decisions identified.",
        one_line_summary="[dry-run] Weekly digest stub.",
    )


def write_narrative(
    metrics: WeekMetrics,
    bottlenecks: list[PrBottleneck],
    reviewer_loads: list[ReviewerLoad],
    merged_prs: list[dict],
    days: int,
    dry_run: bool = False,
) -> DigestNarrative:
    if dry_run:
        return _stub()

    merged_summary = [
        {"number": p["number"], "title": p["title"], "url": p["html_url"]}
        for p in merged_prs[:20]
    ]

    payload = {
        "window_days": days,
        "report_date": date.today().isoformat(),
        "metrics": {
            "prs_merged": metrics.prs_merged,
            "median_cycle_hours": metrics.median_cycle_hours,
            "median_time_to_first_review_hours": metrics.median_time_to_first_review_hours,
            "stale_open_prs": metrics.stale_prs,
            "aging_open_bugs": metrics.aging_open_bugs,
            "throughput_trend_vs_4w_avg": metrics.throughput_trend,
        },
        "bottlenecks": bottlenecks[:10],
        "overloaded_reviewers": reviewer_loads[:5],
        "merged_prs": merged_summary,
    }

    return llm_client.call_structured(
        system=_SYSTEM,
        messages=[{"role": "user", "content": json.dumps(payload, indent=2)}],
        schema=DigestNarrative,
        max_tokens=1024,
    )
