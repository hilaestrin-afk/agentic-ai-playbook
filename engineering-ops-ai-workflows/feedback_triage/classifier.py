"""
LLM step: classifies GitHub issues.

Two modes:
- Per-issue (batch_size=1): one call per issue — simple, easy to debug.
- Batch (batch_size=N): N issues per call — ~10-20x fewer API calls and
  roughly the same total cost since the overhead per call is small.

Both modes validate per-item and fall back to needs_review on failure.
"""
from __future__ import annotations

import json
import logging
import re

from pydantic import BaseModel

from common import llm_client
from .models import IssueClassification, IssueType, Severity

log = logging.getLogger(__name__)

_SYSTEM = """\
You are a Product Operations analyst classifying GitHub issues for trufflesecurity/trufflehog,
a secret scanning tool used by security engineers.

For each issue, return a JSON classification. Be conservative: if unsure about type or severity, pick the safer option and set confidence below 0.7.

Product areas include (but are not limited to):
- detectors (individual credential scanners)
- false positives / false negatives
- CI/CD integration
- performance / scanning speed
- output formats / reporting
- installation / setup
- documentation
- API / SDK
"""

_BATCH_SYSTEM = _SYSTEM + """
You will receive a list of issues. Return a JSON object with key "classifications":
a list of classification objects in the SAME ORDER as the input list.
Every input issue must have exactly one classification in the output.
"""


class _BatchResult(BaseModel):
    classifications: list[IssueClassification]


def _fallback(issue: dict) -> IssueClassification:
    return IssueClassification(
        issue_number=issue["number"],
        issue_type=IssueType.question,
        product_area="unknown",
        severity=Severity.medium,
        one_line_summary=issue["title"][:120],
        confidence=0.0,
        needs_review=True,
    )


# --dry-run only: rough rules that stand in for the LLM so the demo shows realistic themes.
_DEMO_AREAS: list[tuple[str, re.Pattern]] = [
    (area, re.compile(pattern, re.I))
    for area, pattern in (
        ("false positives", r"false.?(positive|verif)|\bFP\b"),
        ("CI/CD integration", r"github.?action|pre-?commit|\bhook|\bCI\b|pipeline"),
        ("performance", r"slow|performance|memory|timeout|hang"),
        ("output formats", r"json|sarif|output|report"),
        ("installation", r"install|homebrew|brew|windows|binary"),
        ("detectors", r"detect|api.?key|token|credential|secret"),
    )
]
_DEMO_LABELS = {
    "bug": IssueType.bug,
    "enhancement": IssueType.feature_request,
    "question": IssueType.question,
    "documentation": IssueType.docs,
}


def _stub(issue: dict) -> IssueClassification:
    title = issue["title"]
    labels = [label["name"].lower() for label in issue.get("labels", [])]
    issue_type = next((_DEMO_LABELS[name] for name in labels if name in _DEMO_LABELS), None)
    return IssueClassification(
        issue_number=issue["number"],
        issue_type=issue_type or IssueType.question,
        product_area=next((a for a, pattern in _DEMO_AREAS if pattern.search(title)), "other"),
        severity=Severity.high if issue_type == IssueType.bug else Severity.medium,
        one_line_summary=title,
        # Unlabelled issues go to the review queue, as a low-confidence LLM answer would
        confidence=0.9 if issue_type else 0.5,
        needs_review=issue_type is None,
    )


def classify_issue(issue: dict, dry_run: bool = False) -> IssueClassification:
    if dry_run:
        return _stub(issue)

    payload = (
        f"Issue #{issue['number']}: {issue['title']}\n\n"
        f"{(issue.get('body') or '')[:600]}"
    )

    try:
        result = llm_client.call_structured(
            system=_SYSTEM,
            messages=[{"role": "user", "content": payload}],
            schema=IssueClassification,
            max_tokens=512,
        )
        result.issue_number = issue["number"]
        if result.confidence < 0.7:
            result.needs_review = True
        return result
    except ValueError as exc:
        log.warning("Classification failed for #%d, sending to review: %s", issue["number"], exc)
        return _fallback(issue)


def _classify_chunk(chunk: list[dict]) -> list[IssueClassification]:
    """Classify a batch of issues in one LLM call. Falls back per-item on failure."""
    payload = [
        {
            "number": issue["number"],
            "title": issue["title"],
            "body": (issue.get("body") or "")[:400],
        }
        for issue in chunk
    ]

    try:
        result = llm_client.call_structured(
            system=_BATCH_SYSTEM,
            messages=[{"role": "user", "content": json.dumps(payload, indent=2)}],
            schema=_BatchResult,
            max_tokens=512 * len(chunk),
        )
        # Validate count match and pin issue_number from input
        if len(result.classifications) != len(chunk):
            raise ValueError(
                f"Batch returned {len(result.classifications)} items for {len(chunk)} inputs"
            )
        out = []
        for cls, issue in zip(result.classifications, chunk):
            cls.issue_number = issue["number"]
            if cls.confidence < 0.7:
                cls.needs_review = True
            out.append(cls)
        return out
    except (ValueError, Exception) as exc:
        log.warning("Batch classification failed (%s), falling back per-issue…", exc)
        return [classify_issue(issue) for issue in chunk]


def classify_batch(
    issues: list[dict],
    dry_run: bool = False,
    batch_size: int = 1,
) -> list[IssueClassification]:
    """
    Classify all issues.

    batch_size=1  — one call per issue (default, most debuggable).
    batch_size=N  — N issues per call, ~N× fewer calls at similar total cost.
    """
    if dry_run:
        return [_stub(issue) for issue in issues]

    if batch_size <= 1:
        results = []
        for i, issue in enumerate(issues, 1):
            log.info("Classifying %d/%d: #%d", i, len(issues), issue["number"])
            results.append(classify_issue(issue))
        return results

    # Batch mode
    results = []
    total_chunks = (len(issues) + batch_size - 1) // batch_size
    for chunk_idx in range(0, len(issues), batch_size):
        chunk = issues[chunk_idx : chunk_idx + batch_size]
        chunk_num = chunk_idx // batch_size + 1
        log.info(
            "Classifying batch %d/%d (issues %d–%d)…",
            chunk_num, total_chunks,
            chunk[0]["number"], chunk[-1]["number"],
        )
        results.extend(_classify_chunk(chunk))

    log.info(
        "Batch classification complete: %d issues in %d API calls "
        "(vs. %d calls per-issue, ~%.1f× reduction)",
        len(issues), total_chunks, len(issues),
        len(issues) / total_chunks if total_chunks else 1,
    )
    return results
