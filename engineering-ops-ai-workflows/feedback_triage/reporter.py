"""
LLM steps: generate theme summaries, then add rationale for each theme.
Writes Markdown report + CSV.
"""
from __future__ import annotations

import csv
import json
import logging
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from common import llm_client
from common.config import DEMO_BANNER, PORTFOLIO_REPO_URL
from common.markdown import md_text as _md
from .models import IssueClassification, Theme

log = logging.getLogger(__name__)

# Only the highest-scoring themes are sent to the LLM. Themes past this limit keep
# the representative summary set by the clusterer and get no rationale.
LLM_THEME_LIMIT = 20
_NOT_GENERATED = "Not generated; see LLM generation warnings."
_ERROR_LIMIT = 160  # characters of an error message shown in the report; the log has it all
_FENCED = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.S | re.I)


def _short_error(exc: Exception) -> str:
    """One line, cut to a readable length: some errors span many lines."""
    text = " ".join(f"{type(exc).__name__}: {exc}".split())
    return text if len(text) <= _ERROR_LIMIT else text[: _ERROR_LIMIT - 1] + "…"


def _strip_fence(text: str) -> str:
    """Remove a Markdown code fence around a reply, on one line or several."""
    match = _FENCED.match(text.strip())
    return match[1] if match else text.strip()

# --- Theme summary generation ---

_SUMMARY_SYSTEM = """\
You are a Product Operations analyst summarising clusters of GitHub issues.
For each theme provided you will receive a list of individual issue summaries.
Write 1-2 sentences describing what the issues in that theme have in common —
the shared user pain or goal — based on ALL the summaries listed, not just one.
Do not name a single issue as representative of the group.
Return JSON with key "summaries": a list of objects with keys "theme_id" and "theme_summary".
"""


class _ThemeSummaryItem(BaseModel):
    theme_id: str
    theme_summary: str


class _ThemeSummaryList(BaseModel):
    summaries: list[_ThemeSummaryItem]


def _mark_generation_error(
    theme: Theme,
    field: Literal["theme_summary", "rationale"],
    message: str,
) -> Theme:
    return theme.model_copy(update={
        field: _NOT_GENERATED,
        "generation_errors": [*theme.generation_errors, message],
    })


def generate_theme_summaries(
    themes: list[Theme],
    classifications: list[IssueClassification],
    dry_run: bool = False,
) -> list[Theme]:
    if dry_run or not themes:
        return [
            t.model_copy(update={"theme_summary": f"[dry-run] Issues like \"{t.theme_summary}\""})
            for t in themes
        ]

    cls_map: dict[int, IssueClassification] = {c.issue_number: c for c in classifications}
    requested_themes = themes[:LLM_THEME_LIMIT]

    payload = []
    for t in requested_themes:
        issue_summaries = [
            cls_map[n].one_line_summary
            for n in t.issue_numbers
            if n in cls_map
        ][:15]
        payload.append({
            "theme_id": t.theme_id,
            "label": t.label,
            "issue_count": len(t.issue_numbers),
            "issue_summaries": issue_summaries,
        })

    try:
        result = llm_client.call_structured(
            system=_SUMMARY_SYSTEM,
            messages=[{"role": "user", "content": json.dumps(payload, indent=2)}],
            schema=_ThemeSummaryList,
            max_tokens=2048,
        )
    except Exception as exc:
        log.warning("Theme summary generation failed", exc_info=True)
        detail = f"Theme summary generation failed: {_short_error(exc)}"
        errors = {theme.theme_id: detail for theme in requested_themes}
        summaries = {}
    else:
        errors: dict[str, str] = {}
        summaries: dict[str, str] = {}
        requested_ids = {theme.theme_id for theme in requested_themes}
        for item in result.summaries:
            if item.theme_id not in requested_ids:
                log.warning("Ignoring summary for unexpected theme id %r", item.theme_id)
                continue
            if item.theme_id in summaries:
                errors[item.theme_id] = (
                    f"Theme summary generation returned duplicate entries for theme {item.theme_id}."
                )
                summaries.pop(item.theme_id, None)
            elif not item.theme_summary.strip():
                errors[item.theme_id] = (
                    f"Theme summary generation returned an empty summary for theme {item.theme_id}."
                )
            elif item.theme_id not in errors:
                summaries[item.theme_id] = item.theme_summary

    updated = []
    for theme in requested_themes:
        if theme.theme_id in errors:
            updated.append(_mark_generation_error(theme, "theme_summary", errors[theme.theme_id]))
        elif theme.theme_id not in summaries:
            updated.append(_mark_generation_error(
                theme,
                "theme_summary",
                f"Theme summary generation returned no summary for theme {theme.theme_id}.",
            ))
        else:
            updated.append(theme.model_copy(update={"theme_summary": summaries[theme.theme_id]}))

    return updated + themes[LLM_THEME_LIMIT:]


# --- Rationale generation ---

_RATIONALE_SYSTEM = """\
You are a Product Operations lead writing a triage report for a product team.
For each theme provided, write 1-2 sentences of rationale explaining WHY this theme is at this priority level.

Rules:
- Reference only the counts provided for that theme (issue_count, unique_users, score, critical_issue_count).
- If "escalated" is true, say the theme is listed first because it contains a critical issue, not because of its score.
- Do not describe a single issue as representative of the entire group.
- Do not invent numbers or claims beyond what is given.
Return JSON: a list of objects with keys "theme_id" and "rationale".
"""


def add_rationale(themes: list[Theme], dry_run: bool = False) -> list[Theme]:
    if dry_run or not themes:
        return [
            t.model_copy(update={"rationale": (
                f"[dry-run] Scored on reach ({t.unique_users} users), severity and recency."
            )})
            for t in themes
        ]

    # A rationale rests on the theme's counts, so a missing summary doesn't stop it:
    # the theme is sent without one.
    requested_themes = themes[:LLM_THEME_LIMIT]
    remaining_themes = themes[LLM_THEME_LIMIT:]

    payload = [
        {
            "theme_id": t.theme_id,
            "label": t.label,
            **({"theme_summary": t.theme_summary} if t.theme_summary != _NOT_GENERATED else {}),
            "unique_users": t.unique_users,
            "score": t.score,
            "issue_count": len(t.issue_numbers),
            "escalated": t.escalated,
            "critical_issue_count": len(t.critical_issues),
        }
        for t in requested_themes
    ]

    try:
        raw = llm_client.call(
            system=_RATIONALE_SYSTEM,
            messages=[{"role": "user", "content": json.dumps(payload, indent=2)}],
            max_tokens=2048,
        )
    except Exception as exc:
        log.warning("Rationale generation failed", exc_info=True)
        detail = f"Rationale generation failed: {_short_error(exc)}"
        errors = {theme.theme_id: detail for theme in requested_themes}
        rationales = {}
    else:
        text = _strip_fence(raw)
        try:
            parsed = json.loads(text)
            if not isinstance(parsed, list):
                raise ValueError("expected a JSON list of theme rationales")
        except (json.JSONDecodeError, ValueError) as exc:
            log.warning("Rationale response could not be parsed: %s", exc)
            detail = f"Rationale response could not be parsed: {_short_error(exc)}"
            errors = {theme.theme_id: detail for theme in requested_themes}
            rationales = {}
        else:
            expected_ids = {theme.theme_id for theme in requested_themes}
            errors = {}
            rationales = {}
            for index, item in enumerate(parsed):
                if not isinstance(item, dict) or not isinstance(item.get("theme_id"), str):
                    # Skip only this item. A theme left without a rationale is marked below.
                    log.warning("Ignoring rationale item %d: no valid theme_id", index + 1)
                    continue
                theme_id = item["theme_id"]
                if theme_id not in expected_ids:
                    log.warning("Ignoring rationale for unexpected theme id %r", theme_id)
                    continue
                rationale = item.get("rationale")
                if not isinstance(rationale, str) or not rationale.strip():
                    errors[theme_id] = (
                        f"Rationale generation returned an empty rationale for theme {theme_id}."
                    )
                elif theme_id in rationales:
                    rationales.pop(theme_id, None)
                    errors[theme_id] = (
                        f"Rationale generation returned duplicate entries for theme {theme_id}."
                    )
                elif theme_id not in errors:
                    rationales[theme_id] = rationale

    updated = []
    for theme in requested_themes:
        if theme.theme_id in errors:
            updated.append(_mark_generation_error(theme, "rationale", errors[theme.theme_id]))
        elif theme.theme_id not in rationales:
            updated.append(_mark_generation_error(
                theme,
                "rationale",
                f"Rationale generation returned no rationale for theme {theme.theme_id}.",
            ))
        else:
            updated.append(theme.model_copy(update={"rationale": rationales[theme.theme_id]}))

    return updated + remaining_themes


# --- Report writing ---

def write_reports(
    themes: list[Theme],
    classifications: list[IssueClassification],
    issues: list[dict],
    out_dir: Path,
    dry_run: bool = False,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)

    md_path = out_dir / "triage_report.md"
    csv_path = out_dir / "triage_report.csv"

    issue_by_number = {i["number"]: i for i in issues}
    needs_review = [c for c in classifications if c.needs_review]
    # One line per distinct error: a failed call gives the same error to every theme
    generation_warnings: dict[str, list[str]] = {}
    for theme in themes:
        for error in theme.generation_errors:
            generation_warnings.setdefault(error, []).append(theme.label)

    # --- Markdown ---
    lines = [
        "# Feedback Triage Report\n",
        "> **Data source:** trufflesecurity/trufflehog (public GitHub)  ",
        f"> Generated by [engineering-ops-ai-workflows]({PORTFOLIO_REPO_URL}) (portfolio project)\n",
        *([DEMO_BANNER] if dry_run else []),
        f"**Issues classified:** {len(classifications)}  ",
        f"**Themes identified:** {len(themes)}  ",
        f"**Flagged for review:** {len(needs_review)}\n",
    ]
    if generation_warnings:
        lines += [
            "\n> **LLM GENERATION INCOMPLETE:** Some summaries or rationales were not generated; see the per-theme details below.\n",
            "## LLM Generation Warnings\n",
        ]
        for error, labels in generation_warnings.items():
            if len(labels) == 1:
                lines.append(f"- **{_md(labels[0])}:** {_md(error)}")
            else:
                lines.append(f"- {_md(error)} ({len(labels)} themes)")
        lines.append("")
    lines.append("## Prioritized Themes\n")
    escalated = [theme for theme in themes if theme.escalated]
    if escalated:
        lines.append(
            f"_{len(escalated)} theme(s) contain an issue classified as critical. They are listed "
            "first, whatever their score, so a critical problem reported by one person is never "
            "ranked below common minor ones._\n"
        )
    if any(not theme.rationale for theme in themes[LLM_THEME_LIMIT:]):
        lines.append(
            f"_Only the top {LLM_THEME_LIMIT} of {len(themes)} themes are sent to the LLM for a summary "
            "and rationale. The rest show the summary of one representative issue._\n"
        )

    for rank, theme in enumerate(themes, 1):
        issue_links = ", ".join(
            f"[#{n}]({issue_by_number[n]['html_url']})"
            for n in theme.issue_numbers[:5]
            if n in issue_by_number
        )
        more = f" _(+{len(theme.issue_numbers) - 5} more)_" if len(theme.issue_numbers) > 5 else ""
        lines += [
            f"### {rank}. {theme.label}",
            *([
                "**Escalated, critical issues:** "
                + ", ".join(
                    f"[#{n}]({issue_by_number[n]['html_url']})" if n in issue_by_number else f"#{n}"
                    for n in theme.critical_issues[:5]
                )
                + "  "
            ] if theme.escalated else []),
            f"**Score:** {theme.score:.3f} &nbsp;|&nbsp; **Issues:** {len(theme.issue_numbers)} &nbsp;|&nbsp; **Users:** {theme.unique_users}  ",
            f"**Theme summary:** {theme.theme_summary}  ",
        ]
        if theme.top_issue_titles:
            titles_md = "; ".join(f'"{_md(t)}"' for t in theme.top_issue_titles[:3])
            lines.append(f"**Example issues:** {titles_md}  ")
        lines.append(f"**Issues:** {issue_links}{more}  ")
        if theme.rationale:
            lines.append(f"**Why this priority:** {theme.rationale}\n")
        else:
            lines.append("")

    if needs_review:
        lines += [
            "\n## Flagged for Human Review\n",
            "These items had low model confidence or ambiguous content:\n",
            "| # | Title | Reason |",
            "|---|-------|--------|",
        ]
        for c in needs_review[:30]:
            issue = issue_by_number.get(c.issue_number, {})
            url = issue.get("html_url", "#")
            title = _md(issue.get("title", c.one_line_summary)[:60])
            reason = "low confidence" if c.confidence < 0.7 else "ambiguous"
            lines.append(f"| [#{c.issue_number}]({url}) | {title} | {reason} |")

    md_path.write_text("\n".join(lines) + "\n")
    log.info("Triage Markdown → %s", md_path)

    # --- CSV ---
    with csv_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "rank", "theme_id", "label", "escalated", "critical_issues", "issue_count", "unique_users",
            "score", "theme_summary", "rationale", "generation_errors", "issue_numbers",
        ])
        writer.writeheader()
        for rank, theme in enumerate(themes, 1):
            writer.writerow({
                "rank": rank,
                "theme_id": theme.theme_id,
                "label": theme.label,
                "escalated": theme.escalated,
                "critical_issues": ";".join(str(n) for n in theme.critical_issues),
                "issue_count": len(theme.issue_numbers),
                "unique_users": theme.unique_users,
                "score": theme.score,
                "theme_summary": theme.theme_summary,
                "rationale": theme.rationale,
                "generation_errors": "; ".join(theme.generation_errors),
                "issue_numbers": ";".join(str(n) for n in theme.issue_numbers),
            })
    log.info("Triage CSV → %s", csv_path)

    return md_path, csv_path
