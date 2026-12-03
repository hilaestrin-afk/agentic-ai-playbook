"""
LLM step: takes filtered + grouped PRs, writes customer-facing and
internal release notes. Every item is linked to its source PR.
"""
from __future__ import annotations

import json
import logging

from common import llm_client
from .models import ChangeCategory, ChangeItem, ReleaseNotes

log = logging.getLogger(__name__)

_SYSTEM = """\
You are a Product Operations lead writing release notes for a developer security tool (trufflesecurity/trufflehog).

For each PR provided, write a one-sentence, benefit-first description of what changed.
Then classify it as: New, Improved, Fixed, or Breaking — you may override the preliminary category if the title/body clearly indicates otherwise.
Also write a brief internal_note for CS and Sales: what to tell customers, and any known limitations.

Rules:
- Benefit-first: lead with what the user gains, not what the code does.
- Plain language: no jargon, no "we", no passive voice.
- Every item must reference its PR number. Do not invent facts.
- If the PR title/body is too vague to write a useful note, write "Details pending — see PR." as the summary.
- For the customer_intro: 1-2 sentences introducing this release, plain and factual.
- For internal_summary: 2-3 sentences for CS/Sales on what's notable and what to watch.
"""


_STUB_ITEM = ChangeItem(
    category=ChangeCategory.improved,
    summary="[dry-run] Stub change item.",
    pr_number=0,
    pr_url="https://github.com/trufflesecurity/trufflehog/pull/0",
    internal_note="[dry-run] No internal note.",
)


def write_release_notes(
    grouped_prs: dict[ChangeCategory, list[dict]],
    version_range: str,
    dry_run: bool = False,
) -> ReleaseNotes:
    if dry_run:
        return ReleaseNotes(
            version_range=version_range,
            customer_intro="[dry-run] Release notes stub.",
            changes=[_STUB_ITEM],
            internal_summary="[dry-run] Internal summary stub.",
            known_limitations="",
        )

    all_prs = []
    for cat, prs in grouped_prs.items():
        for pr in prs:
            all_prs.append({
                "number": pr["number"],
                "title": pr["title"],
                "body": (pr.get("body") or "")[:400],
                "url": pr["html_url"],
                "preliminary_category": cat.value,
                "labels": [l["name"] for l in pr.get("labels", [])],
            })

    if not all_prs:
        return ReleaseNotes(
            version_range=version_range,
            customer_intro="No user-facing changes in this range.",
            changes=[],
            internal_summary="No user-facing changes were identified after filtering.",
            known_limitations="",
        )

    payload = {
        "version_range": version_range,
        "prs": all_prs,
    }

    return llm_client.call_structured(
        system=_SYSTEM,
        messages=[{"role": "user", "content": json.dumps(payload, indent=2)}],
        schema=ReleaseNotes,
        max_tokens=4096,
    )
