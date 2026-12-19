"""
Deterministic clustering of classified issues into themes.

Strategy:
1. Group by (issue_type, product_area).
2. Split any group larger than MAX_THEME_SIZE using greedy Jaccard
   keyword-overlap clustering so no theme exceeds ~15 issues.

Jaccard was chosen over an LLM approach because it is fully deterministic,
adds no API cost or latency, and is interpretable: the sub-theme label
surfaces the top shared keywords so a reader can verify the grouping.

The LLM adds rationale text and theme summaries in reporter.py.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict

from .models import IssueClassification, Theme

MAX_THEME_SIZE: int = 15
JACCARD_THRESHOLD: float = 0.15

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


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def _area_key(area: str) -> str:
    return " ".join(area.split()).casefold()


def _theme_id(itype: str, area: str, sub_idx: int = 0) -> str:
    raw = f"{itype}:{_area_key(area)}:{sub_idx}"
    return hashlib.md5(raw.encode()).hexdigest()[:8]


def _top_keywords(items: list[IssueClassification], n: int = 3) -> list[str]:
    freq: dict[str, int] = {}
    for c in items:
        for kw in _keywords(c.one_line_summary):
            freq[kw] = freq.get(kw, 0) + 1
    return sorted(freq, key=lambda k: -freq[k])[:n]


def _sub_cluster(
    items: list[IssueClassification],
    threshold: float = JACCARD_THRESHOLD,
) -> list[list[IssueClassification]]:
    """Greedy keyword-overlap clustering. Returns a list of sub-groups."""
    kw_sets = [_keywords(c.one_line_summary) for c in items]
    clusters: list[list[int]] = []
    assigned = [False] * len(items)

    for i in range(len(items)):
        if assigned[i]:
            continue
        group = [i]
        assigned[i] = True
        for j in range(i + 1, len(items)):
            if assigned[j]:
                continue
            # Join if any existing member has sufficient overlap
            if any(_jaccard(kw_sets[j], kw_sets[k]) >= threshold for k in group):
                group.append(j)
                assigned[j] = True
        clusters.append(group)

    return [[items[k] for k in g] for g in clusters]


def cluster(
    classifications: list[IssueClassification],
    issues: list[dict],
    max_theme_size: int = MAX_THEME_SIZE,
    jaccard_threshold: float = JACCARD_THRESHOLD,
) -> list[Theme]:
    user_by_number: dict[int, str] = {
        i["number"]: (i.get("user") or {}).get("login", "unknown")
        for i in issues
    }
    title_by_number: dict[int, str] = {i["number"]: i.get("title", "") for i in issues}

    # Step 1: group by (issue_type, product_area). Areas are free text from the
    # classifier, so "Login" and "login " are the same area: one theme, one ID.
    groups: dict[tuple, list[IssueClassification]] = defaultdict(list)
    for c in classifications:
        if not c.needs_review:
            groups[(c.issue_type, _area_key(c.product_area))].append(c)

    themes: list[Theme] = []
    for (itype, area_key), items in groups.items():
        # Label with the spelling used most (the first seen on a tie)
        area = Counter(c.product_area.strip() for c in items).most_common(1)[0][0]
        # Step 2: split large groups
        if len(items) > max_theme_size:
            sub_groups = _sub_cluster(items, threshold=jaccard_threshold)
        else:
            sub_groups = [items]

        for sub_idx, sub_items in enumerate(sub_groups):
            users = {user_by_number.get(c.issue_number, "unknown") for c in sub_items}
            representative = max(sub_items, key=lambda c: c.confidence)
            tid = _theme_id(itype, area_key, sub_idx)

            if len(sub_groups) > 1:
                top_kws = _top_keywords(sub_items, n=3)
                label = f"{area} — {itype.replace('_', ' ')}: {', '.join(top_kws)}" if top_kws else f"{area} — {itype.replace('_', ' ')} ({sub_idx + 1})"
            else:
                label = f"{area} — {itype.replace('_', ' ')}"

            top_titles = [
                title_by_number[c.issue_number]
                for c in sorted(sub_items, key=lambda c: -c.confidence)[:3]
                if c.issue_number in title_by_number
            ]

            themes.append(Theme(
                theme_id=tid,
                label=label,
                issue_numbers=[c.issue_number for c in sub_items],
                unique_users=len(users),
                theme_summary=representative.one_line_summary,  # LLM overwrites in reporter
                top_issue_titles=top_titles,
                score=0.0,
            ))

    return themes
