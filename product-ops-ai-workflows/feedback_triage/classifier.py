"""
LLM step: classifies each issue individually.
On parse failure, retries once; if still failing, marks needs_review=True.
"""
from __future__ import annotations

import logging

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


def _stub(issue_number: int) -> IssueClassification:
    return IssueClassification(
        issue_number=issue_number,
        issue_type=IssueType.feature_request,
        product_area="unknown",
        severity=Severity.medium,
        one_line_summary="[dry-run] Stub classification.",
        confidence=1.0,
        needs_review=False,
    )


def classify_issue(issue: dict, dry_run: bool = False) -> IssueClassification:
    if dry_run:
        return _stub(issue["number"])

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
        return IssueClassification(
            issue_number=issue["number"],
            issue_type=IssueType.question,
            product_area="unknown",
            severity=Severity.medium,
            one_line_summary=issue["title"][:120],
            confidence=0.0,
            needs_review=True,
        )


def classify_batch(issues: list[dict], dry_run: bool = False) -> list[IssueClassification]:
    results = []
    for i, issue in enumerate(issues, 1):
        log.info("Classifying %d/%d: #%d", i, len(issues), issue["number"])
        results.append(classify_issue(issue, dry_run=dry_run))
    return results
