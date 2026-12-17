"""
Deterministic noise filter. Removes PRs that are internal bookkeeping
and have no customer-visible impact. Logs everything it drops.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

log = logging.getLogger(__name__)

# Title patterns that indicate internal-only changes
_NOISE_PATTERNS: list[re.Pattern] = [
    re.compile(r"\bchore\b", re.I),
    re.compile(r"^ci[:(/ \-]|^cd[:(/ \-]|github.?action", re.I),
    re.compile(r"\bdependabot\b|^bump\s+\S+.*\bfrom\b.*\bto\b|\bdeps?\b.*bump|\bbump\b.*dep", re.I),
    re.compile(r"\brefactor\b", re.I),
    re.compile(r"\blint\b|\bformat\b|\bstyle\b", re.I),
    re.compile(r"\btest(s|ing)?\b", re.I),
    re.compile(r"\btypo\b", re.I),
    re.compile(r"\bcleanup\b|\bclean up\b", re.I),
    re.compile(r"^Merge (branch|pull request)", re.I),
]

_NOISE_LABELS: frozenset[str] = frozenset({
    "chore", "ci", "dependencies", "refactor", "internal",
    "tests", "documentation-only", "lint",
})


@dataclass
class FilterLog:
    kept: list[dict]
    dropped: list[tuple[dict, str]]  # (pr, reason)


def filter_prs(prs: list[dict]) -> FilterLog:
    kept: list[dict] = []
    dropped: list[tuple[dict, str]] = []

    for pr in prs:
        reason = _noise_reason(pr)
        if reason:
            dropped.append((pr, reason))
            log.debug("Filtered PR #%d (%s): %s", pr["number"], pr["title"][:60], reason)
        else:
            kept.append(pr)

    log.info("Filter: kept %d, dropped %d PRs", len(kept), len(dropped))
    if dropped:
        log.info("Dropped PRs:")
        for pr, reason in dropped:
            log.info("  #%d %s — %s", pr["number"], pr["title"][:60], reason)

    return FilterLog(kept=kept, dropped=dropped)


def _noise_reason(pr: dict) -> str:
    title = pr.get("title", "")
    labels = {l["name"].lower() for l in pr.get("labels", [])}

    for pattern in _NOISE_PATTERNS:
        if pattern.search(title):
            return f"title matches noise pattern: {pattern.pattern}"

    for label in labels:
        if label in _NOISE_LABELS:
            return f"noise label: {label}"

    return ""
