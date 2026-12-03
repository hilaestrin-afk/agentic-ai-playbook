"""
Deterministic clustering of classified issues into themes.

Strategy: group by (issue_type, product_area), then merge groups that
share keywords in their one-line summaries.
No LLM. The LLM adds rationale text in reporter.py.
"""
from __future__ import annotations

import hashlib
import re
from collections import defaultdict

from .models import IssueClassification, Theme


_STOP_WORDS = frozenset({
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "could",
    "should", "may", "might", "shall", "can", "need", "must", "to", "of",
    "in", "on", "for", "with", "and", "or", "but", "not", "no", "it",
    "this", "that", "when", "i", "my", "we", "our",
})


def _keywords(text: str) -> frozenset[str]:
    tokens = re.findall(r"[a-z]+", text.lower())
    return frozenset(t for t in tokens if t not in _STOP_WORDS and len(t) > 2)


def _theme_id(issue_type: str, product_area: str) -> str:
    raw = f"{issue_type}:{product_area.lower()}"
    return hashlib.md5(raw.encode()).hexdigest()[:8]


def cluster(
    classifications: list[IssueClassification],
    issues: list[dict],
) -> list[Theme]:
    # Build lookup: issue_number → user login
    user_by_number: dict[int, str] = {
        i["number"]: (i.get("user") or {}).get("login", "unknown")
        for i in issues
    }

    # Group by (issue_type, product_area)
    groups: dict[tuple, list[IssueClassification]] = defaultdict(list)
    for c in classifications:
        if not c.needs_review:
            groups[(c.issue_type, c.product_area)].append(c)

    themes: list[Theme] = []
    for (itype, area), items in groups.items():
        users = {user_by_number.get(c.issue_number, "unknown") for c in items}
        representative = max(items, key=lambda c: c.confidence)
        tid = _theme_id(itype, area)
        themes.append(Theme(
            theme_id=tid,
            label=f"{area} — {itype.replace('_', ' ')}",
            issue_numbers=[c.issue_number for c in items],
            unique_users=len(users),
            representative_summary=representative.one_line_summary,
            score=0.0,  # filled by scorer
        ))

    return themes
