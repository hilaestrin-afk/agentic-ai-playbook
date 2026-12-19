"""
LLM step: takes pre-computed metrics + bottleneck data,
writes a short leadership narrative.
"""
from __future__ import annotations

import json
import logging

from common import llm_client
from .models import DigestNarrative
from .metrics import WeekMetrics
from .bottlenecks import PendingReviewRequests, PrBottleneck
from .narrative_check import check_narrative

log = logging.getLogger(__name__)

_SYSTEM = """\
You are a Product Operations lead writing a weekly delivery digest for engineering leadership.
Your job is to write a concise, factual narrative based ONLY on the metrics and data you are given.

Rules:
- Use only the numbers provided. Do not compute new numbers, invent issues, or add PR titles not in the data.
- Include specific PR links when they appear in the data.
- Write in plain prose, not bullet points.
- Be direct: flag real risks and decisions needed, not vague concerns.
- Keep each field to 1-3 sentences.
- Throughput: use the pre-formatted "throughput" string exactly — do not restate it differently.
- Describe ages in days or years exactly as given in the data; never round to decades.
- If "data_limits" is present, state affected figures as minimums or uncertain, never as exact totals.
- Words like "strong" or "weak" must agree with the direction field in the throughput data.
- For awaiting-review bottlenecks, use "days_since_last_activity", not "days_open", when describing how long a PR has been waiting.
- "pending_review_requests" counts open PRs where someone is a requested reviewer. Call them pending review requests, never a person's total workload."""


def _stub(
    metrics: WeekMetrics,
    bottlenecks: list[PrBottleneck],
    review_requests: list[PendingReviewRequests],
    merged_prs: list[dict],
    days: int,
) -> DigestNarrative:
    """Rule-based text for --dry-run, built from the same numbers the LLM would get."""
    moved = f"{metrics.prs_merged} PRs merged in the last {days} days"
    if merged_prs:
        moved += f", including \"{merged_prs[0]['title']}\" ({merged_prs[0]['html_url']})"
    risk = f"{metrics.stale_text} stale open PRs and {metrics.aging_open_bugs} aging open bugs"
    if bottlenecks:
        risk += f"; the oldest blocked PR has been open {bottlenecks[0]['days_open']} days ({bottlenecks[0]['url']})"
    decision = "No open PR has a pending review request"
    if review_requests:
        top = review_requests[0]
        decision = (
            f"Whether to rebalance reviews: {top['login']} has the most pending review "
            f"requests ({top['pending_requests']})"
        )
    return DigestNarrative(
        what_moved=f"[dry-run] {moved}.",
        at_risk=f"[dry-run] {risk}.",
        needs_decision=f"[dry-run] {decision}.",
        one_line_summary=(
            f"[dry-run] {metrics.prs_merged} PRs merged, {metrics.stale_text} stale PRs, "
            f"{metrics.aging_open_bugs} aging bugs."
        ),
    )


def _build_payload(
    metrics: WeekMetrics,
    bottlenecks: list[PrBottleneck],
    review_requests: list[PendingReviewRequests],
    merged_prs: list[dict],
    days: int,
    report_date: str,
) -> dict:
    trend = metrics.throughput_trend
    direction = "above" if trend >= 1.0 else "below"
    pct = abs(round((trend - 1.0) * 100))

    merged_summary = [
        {"number": p["number"], "title": p["title"], "url": p["html_url"]}
        for p in merged_prs[:20]
    ]

    # Only mentioned when real review timestamps exist
    review_metrics = {}
    if metrics.median_time_to_first_review_hours is not None:
        review_metrics = {
            "median_time_to_first_review_hours": metrics.median_time_to_first_review_hours,
            "prs_in_first_review_median": metrics.reviewed_prs,
        }

    return {
        "window_days": days,
        "report_date": report_date,
        "metrics": {
            "prs_merged": metrics.prs_merged,
            "throughput": (
                f"{metrics.merged_per_week:.1f} PRs merged per week in this window vs. "
                f"{metrics.baseline_per_week:.1f} per week over the last 4 weeks "
                f"({trend:.2f}× — {pct}% {direction} average)"
            ),
            "throughput_direction": direction,
            "median_cycle_hours": metrics.median_cycle_hours,
            **review_metrics,
            "stale_open_prs": metrics.stale_text if metrics.open_prs_cut_off else metrics.stale_prs,
            "aging_open_bugs": metrics.aging_open_bugs,
        },
        **({"data_limits": metrics.data_notes} if metrics.data_notes else {}),
        "bottlenecks": [
            {
                "number": b["number"],
                "title": b["title"],
                "url": b["url"],
                "days_open": b["days_open"],
                "days_since_last_activity": b["days_since_last_activity"],
                "reason": b["reason"],
            }
            for b in bottlenecks[:10]
        ],
        "pending_review_requests": review_requests[:5],
        "merged_prs": merged_summary,
    }


def write_narrative(
    metrics: WeekMetrics,
    bottlenecks: list[PrBottleneck],
    review_requests: list[PendingReviewRequests],
    merged_prs: list[dict],
    days: int,
    report_date: str,
    dry_run: bool = False,
) -> DigestNarrative:
    if dry_run:
        return _stub(metrics, bottlenecks, review_requests, merged_prs, days)

    payload = _build_payload(metrics, bottlenecks, review_requests, merged_prs, days, report_date)

    narrative = llm_client.call_structured(
        system=_SYSTEM,
        messages=[{"role": "user", "content": json.dumps(payload, indent=2)}],
        schema=DigestNarrative,
        max_tokens=1024,
    )

    fields = [narrative.what_moved, narrative.at_risk, narrative.needs_decision, narrative.one_line_summary]
    check = check_narrative(fields, payload)

    if not check.passed:
        log.warning(
            "Narrative check failed — suspicious numbers not in payload: %s. Retrying…",
            check.suspicious,
        )
        error_note = (
            f"The previous response contained numbers not found in the input data: "
            f"{check.suspicious}. Please rewrite using ONLY numbers from the payload."
        )
        narrative = llm_client.call_structured(
            system=_SYSTEM,
            messages=[
                {"role": "user", "content": json.dumps(payload, indent=2)},
                {"role": "assistant", "content": narrative.model_dump_json()},
                {"role": "user", "content": error_note},
            ],
            schema=DigestNarrative,
            max_tokens=1024,
        )
        fields = [narrative.what_moved, narrative.at_risk, narrative.needs_decision, narrative.one_line_summary]
        check = check_narrative(fields, payload)
        if not check.passed:
            log.warning(
                "Narrative check failed again after retry — marking needs_review. Suspicious: %s",
                check.suspicious,
            )
            return narrative.model_copy(update={"needs_review": True})

    return narrative
