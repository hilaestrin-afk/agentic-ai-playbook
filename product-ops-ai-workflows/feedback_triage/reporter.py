"""
LLM steps: generate theme summaries, then add rationale for each theme.
Writes Markdown report + CSV.
"""
from __future__ import annotations

import csv
import json
import logging
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from common import llm_client
from common.config import PORTFOLIO_REPO_URL
from .models import IssueClassification, Theme

log = logging.getLogger(__name__)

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
        field: "Not generated; see LLM generation warnings.",
        "generation_errors": [*theme.generation_errors, message],
    })


def generate_theme_summaries(
    themes: list[Theme],
    classifications: list[IssueClassification],
    dry_run: bool = False,
) -> list[Theme]:
    if dry_run or not themes:
        return [
            t.model_copy(update={"theme_summary": "[dry-run] Stub theme summary."})
            for t in themes
        ]

    cls_map: dict[int, IssueClassification] = {c.issue_number: c for c in classifications}
    requested_themes = themes[:20]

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
        detail = f"Theme summary generation failed: {type(exc).__name__}: {exc}"
        log.warning("%s", detail)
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
    for theme in themes:
        if theme not in requested_themes:
            updated.append(_mark_generation_error(
                theme,
                "theme_summary",
                "Theme summary generation skipped: only the first 20 themes are sent per request.",
            ))
        elif theme.theme_id in errors:
            updated.append(_mark_generation_error(theme, "theme_summary", errors[theme.theme_id]))
        elif theme.theme_id not in summaries:
            updated.append(_mark_generation_error(
                theme,
                "theme_summary",
                f"Theme summary generation returned no summary for theme {theme.theme_id}.",
            ))
        else:
            updated.append(theme.model_copy(update={"theme_summary": summaries[theme.theme_id]}))

    return updated


# --- Rationale generation ---

_RATIONALE_SYSTEM = """\
You are a Product Operations lead writing a triage report for a product team.
For each theme provided, write 1-2 sentences of rationale explaining WHY this theme is at this priority level.

Rules:
- Reference only the counts provided for that theme (issue_count, unique_users, score).
- Do not describe a single issue as representative of the entire group.
- Do not invent numbers or claims beyond what is given.
Return JSON: a list of objects with keys "theme_id" and "rationale".
"""


def add_rationale(themes: list[Theme], dry_run: bool = False) -> list[Theme]:
    if dry_run or not themes:
        return [t.model_copy(update={"rationale": "[dry-run] Stub rationale."}) for t in themes]

    requested_themes = themes[:20]
    eligible_themes = [
        theme for theme in requested_themes
        if not theme.generation_errors
        and theme.theme_summary
        != "Not generated; see LLM generation warnings."
    ]
    if not eligible_themes:
        return [
            _mark_generation_error(
                theme,
                "rationale",
                "Rationale generation skipped because its theme summary is unavailable."
            )
            if theme.generation_errors
            else _mark_generation_error(
                theme,
                "rationale",
                "Rationale generation skipped: only the first 20 themes are sent per request.",
            )
            for theme in themes
        ]

    payload = [
        {
            "theme_id": t.theme_id,
            "label": t.label,
            "theme_summary": t.theme_summary,
            "unique_users": t.unique_users,
            "score": t.score,
            "issue_count": len(t.issue_numbers),
        }
        for t in eligible_themes
    ]

    try:
        raw = llm_client.call(
            system=_RATIONALE_SYSTEM,
            messages=[{"role": "user", "content": json.dumps(payload, indent=2)}],
            max_tokens=2048,
        )
    except Exception as exc:
        detail = f"Rationale generation failed: {type(exc).__name__}: {exc}"
        log.warning("%s", detail)
        errors = {theme.theme_id: detail for theme in eligible_themes}
        rationales = {}
    else:
        text = raw.strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines and lines[-1].strip() == "```":
                text = "\n".join(lines[1:-1]).strip()
                if text.startswith("json"):
                    text = text[4:].strip()
        try:
            parsed = json.loads(text)
            if not isinstance(parsed, list):
                raise ValueError("expected a JSON list of theme rationales")
        except (json.JSONDecodeError, ValueError) as exc:
            detail = f"Rationale response could not be parsed: {exc}"
            log.warning("%s", detail)
            errors = {theme.theme_id: detail for theme in eligible_themes}
            rationales = {}
        else:
            expected_ids = {theme.theme_id for theme in eligible_themes}
            errors = {}
            rationales = {}
            for index, item in enumerate(parsed):
                if not isinstance(item, dict) or not isinstance(item.get("theme_id"), str):
                    detail = f"Rationale response item {index + 1} has no valid theme_id."
                    log.warning("%s", detail)
                    errors.update({theme_id: detail for theme_id in expected_ids})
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
    for theme in themes:
        if theme not in eligible_themes:
            message = (
                "Rationale generation skipped because its theme summary is unavailable."
                if theme.generation_errors
                else "Rationale generation skipped: only the first 20 themes are sent per request."
            )
            updated.append(_mark_generation_error(theme, "rationale", message))
        elif theme.theme_id in errors:
            updated.append(_mark_generation_error(theme, "rationale", errors[theme.theme_id]))
        elif theme.theme_id not in rationales:
            updated.append(_mark_generation_error(
                theme,
                "rationale",
                f"Rationale generation returned no rationale for theme {theme.theme_id}.",
            ))
        else:
            updated.append(theme.model_copy(update={"rationale": rationales[theme.theme_id]}))

    return updated


# --- Report writing ---

def write_reports(
    themes: list[Theme],
    classifications: list[IssueClassification],
    issues: list[dict],
    out_dir: Path,
) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)

    md_path = out_dir / "triage_report.md"
    csv_path = out_dir / "triage_report.csv"

    issue_by_number = {i["number"]: i for i in issues}
    needs_review = [c for c in classifications if c.needs_review]
    generation_warnings = [
        (theme.label, error)
        for theme in themes
        for error in theme.generation_errors
    ]

    # --- Markdown ---
    lines = [
        "# Feedback Triage Report\n",
        "> **Data source:** trufflesecurity/trufflehog (public GitHub)  ",
        f"> Generated by [product-ops-ai-workflows]({PORTFOLIO_REPO_URL}) (portfolio project)\n",
        f"**Issues classified:** {len(classifications)}  ",
        f"**Themes identified:** {len(themes)}  ",
        f"**Flagged for review:** {len(needs_review)}\n",
    ]
    if generation_warnings:
        lines += [
            "\n> **LLM GENERATION INCOMPLETE:** Some summaries or rationales were not generated; see the per-theme details below.\n",
            "## LLM Generation Warnings\n",
        ]
        lines.extend(f"- **{label}:** {error}" for label, error in generation_warnings)
        lines.append("")
    lines.append("## Prioritized Themes\n")

    for rank, theme in enumerate(themes, 1):
        issue_links = ", ".join(
            f"[#{n}]({issue_by_number[n]['html_url']})"
            for n in theme.issue_numbers[:5]
            if n in issue_by_number
        )
        more = f" _(+{len(theme.issue_numbers) - 5} more)_" if len(theme.issue_numbers) > 5 else ""
        lines += [
            f"### {rank}. {theme.label}",
            f"**Score:** {theme.score:.3f} &nbsp;|&nbsp; **Issues:** {len(theme.issue_numbers)} &nbsp;|&nbsp; **Users:** {theme.unique_users}  ",
            f"**Theme summary:** {theme.theme_summary}  ",
        ]
        if theme.top_issue_titles:
            titles_md = "; ".join(f'"{t}"' for t in theme.top_issue_titles[:3])
            lines.append(f"**Example issues:** {titles_md}  ")
        lines.append(f"**Issues:** {issue_links}{more}  ")
        lines.append(f"**Why this priority:** {theme.rationale}\n")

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
            title = issue.get("title", c.one_line_summary)[:60]
            reason = "low confidence" if c.confidence < 0.7 else "ambiguous"
            lines.append(f"| [#{c.issue_number}]({url}) | {title} | {reason} |")

    md_path.write_text("\n".join(lines) + "\n")
    log.info("Triage Markdown → %s", md_path)

    # --- CSV ---
    with csv_path.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "rank", "theme_id", "label", "issue_count", "unique_users",
            "score", "theme_summary", "rationale", "generation_errors", "issue_numbers",
        ])
        writer.writeheader()
        for rank, theme in enumerate(themes, 1):
            writer.writerow({
                "rank": rank,
                "theme_id": theme.theme_id,
                "label": theme.label,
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
