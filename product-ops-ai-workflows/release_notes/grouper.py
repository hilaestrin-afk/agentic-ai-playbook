"""
Deterministic grouper. Assigns a preliminary category to each PR based
on labels and title keywords. The LLM writer may override this per-item.
"""
from __future__ import annotations

import re
from .models import ChangeCategory


_BREAKING_LABELS = frozenset({"breaking-change", "breaking", "semver: major"})
_FIX_LABELS = frozenset({"bug", "fix", "type: bug", "kind/bug"})
_NEW_LABELS = frozenset({"feature", "enhancement", "type: feature", "kind/feature", "new"})

_BREAKING_RE = re.compile(r"\bbreaking\b|\bremov(e|ed|al)\b|\bdeprecate", re.I)
_FIX_RE = re.compile(r"\bfix(ed|es)?\b|\bbug\b|\bpatch\b|\bregression\b", re.I)
_NEW_RE = re.compile(r"\badd(ed|s)?\b|\bnew\b|\bintroduc", re.I)


def categorize_pr(pr: dict) -> ChangeCategory:
    labels = {l["name"].lower() for l in pr.get("labels", [])}
    title = pr.get("title", "")

    if labels & _BREAKING_LABELS or _BREAKING_RE.search(title):
        return ChangeCategory.breaking
    if labels & _FIX_LABELS or _FIX_RE.search(title):
        return ChangeCategory.fixed
    if labels & _NEW_LABELS or _NEW_RE.search(title):
        return ChangeCategory.new
    return ChangeCategory.improved


def group_prs(prs: list[dict]) -> dict[ChangeCategory, list[dict]]:
    groups: dict[ChangeCategory, list[dict]] = {c: [] for c in ChangeCategory}
    for pr in prs:
        groups[categorize_pr(pr)].append(pr)
    return groups
