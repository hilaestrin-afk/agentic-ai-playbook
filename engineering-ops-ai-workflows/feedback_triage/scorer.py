"""
Deterministic priority scoring. No LLM.

Score = frequency_score × severity_score × recency_score

- frequency_score  = unique_users / max_users_in_set  (0–1)
- severity_score   = {critical:1.0, high:0.75, medium:0.5, low:0.25}
- recency_score    = 1 / (1 + avg_age_days / 30)   (decays over time)

Escalation path: the score multiplies reach by severity, so one critical report
can score far below a hundred cosmetic ones (0.01 vs 0.25 in the README example).
A theme with any critical issue therefore goes on a separate path and is listed
before every other theme, whatever its score. The score itself is unchanged, so
it still ranks themes within each group.
"""
from __future__ import annotations

from datetime import datetime, timezone

from .models import IssueClassification, Severity, Theme

_SEVERITY_WEIGHT = {
    Severity.critical: 1.0,
    Severity.high: 0.75,
    Severity.medium: 0.5,
    Severity.low: 0.25,
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _age_days(issue: dict, now: datetime) -> float:
    created = issue.get("created_at")
    if not created:
        return 0.0
    dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
    return (now - dt).total_seconds() / 86400


def score_themes(
    themes: list[Theme],
    classifications: list[IssueClassification],
    issues: list[dict],
    now: datetime | None = None,
) -> list[Theme]:
    now = now or _now()
    if not themes:
        return themes

    # Build lookups
    class_by_number: dict[int, IssueClassification] = {c.issue_number: c for c in classifications}
    issue_by_number: dict[int, dict] = {i["number"]: i for i in issues}

    # Normalize frequency by the most-reported theme
    max_users = max(t.unique_users for t in themes) or 1

    scored = []
    for theme in themes:
        freq = theme.unique_users / max_users

        # Severity: average over issues in theme
        severities = [
            _SEVERITY_WEIGHT.get(class_by_number[n].severity, 0.5)
            for n in theme.issue_numbers
            if n in class_by_number
        ]
        sev = sum(severities) / len(severities) if severities else 0.5

        # Recency: based on average age of issues in theme
        ages = [_age_days(issue_by_number[n], now) for n in theme.issue_numbers if n in issue_by_number]
        avg_age = sum(ages) / len(ages) if ages else 30.0
        recency = 1.0 / (1.0 + avg_age / 30.0)

        score = round(freq * sev * recency, 4)
        critical = [
            n for n in theme.issue_numbers
            if n in class_by_number and class_by_number[n].severity == Severity.critical
        ]
        scored.append(theme.model_copy(update={"score": score, "critical_issues": critical}))

    # Escalated themes first, then by score within each group
    return sorted(scored, key=lambda t: (t.escalated, t.score), reverse=True)
