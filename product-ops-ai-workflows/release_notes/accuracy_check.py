"""
Compares generated release notes with the real published release body
from the GitHub releases endpoint (if available for the same tag).

Deterministic: finds overlapping PR numbers and measures coverage.
No LLM used here.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

log = logging.getLogger(__name__)

_PR_RE = re.compile(r"#(\d+)|/pull/(\d+)")


def _extract_pr_numbers(text: str) -> set[int]:
    return {int(m.group(1) or m.group(2)) for m in _PR_RE.finditer(text)}


@dataclass
class AccuracyReport:
    real_tag: str
    real_pr_count: int
    generated_pr_count: int
    shared_prs: set[int]
    only_in_real: set[int]
    only_in_generated: set[int]
    coverage_pct: float  # % of real PRs that appear in generated notes

    def as_markdown(self) -> str:
        lines = [
            "## Accuracy Check vs. Published Release Notes\n",
            f"**Tag:** `{self.real_tag}`  ",
            f"**Real notes PRs:** {self.real_pr_count}  ",
            f"**Generated PRs:** {self.generated_pr_count}  ",
            f"**Coverage:** {self.coverage_pct:.0f}% of real PRs appear in generated notes\n",
        ]
        if self.only_in_real:
            nums = ", ".join(f"#{n}" for n in sorted(self.only_in_real))
            lines.append(f"**In real notes but not generated** (filtered or missed): {nums}\n")
        if self.only_in_generated:
            nums = ", ".join(f"#{n}" for n in sorted(self.only_in_generated))
            lines.append(f"**In generated but not real notes** (extra): {nums}\n")
        lines.append(
            "_Note: differences are expected — the filter removes noise PRs (CI, deps, refactors) "
            "that often appear in raw release notes._"
        )
        return "\n".join(lines)


def compare(
    releases: list[dict],
    to_ref: str,
    generated_notes_text: str,
) -> AccuracyReport | None:
    real = next((r for r in releases if r.get("tag_name") == to_ref), None)
    if not real:
        log.info("No published release found for tag %s — skipping accuracy check.", to_ref)
        return None

    real_body = real.get("body") or ""
    real_prs = _extract_pr_numbers(real_body)
    generated_prs = _extract_pr_numbers(generated_notes_text)

    shared = real_prs & generated_prs
    coverage = (len(shared) / len(real_prs) * 100) if real_prs else 100.0

    return AccuracyReport(
        real_tag=to_ref,
        real_pr_count=len(real_prs),
        generated_pr_count=len(generated_prs),
        shared_prs=shared,
        only_in_real=real_prs - generated_prs,
        only_in_generated=generated_prs - real_prs,
        coverage_pct=coverage,
    )
