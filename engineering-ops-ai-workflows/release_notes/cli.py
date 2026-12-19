from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from common.config import DEMO_BANNER, DEMO_DIR, PORTFOLIO_REPO_URL
from common.github_client import fetch_pull_requests, fetch_releases, snapshot_exists
from .filter import filter_prs
from .grouper import group_prs, ChangeCategory
from .writer import write_release_notes
from .accuracy_check import compare
from .models import ReleaseNotes

log = logging.getLogger(__name__)

OUT_DIR = Path(__file__).parent / "examples"
_DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def run(
    from_ref: str,
    to_ref: str,
    dry_run: bool = False,
    offline: bool = False,
    refresh: bool = False,
) -> None:
    if not refresh and not offline and snapshot_exists():
        log.info("Snapshot found — using cached data (pass --refresh to fetch live)")
        offline = True
    log.info("Fetching merged PRs (offline=%s)…", offline)
    prs = fetch_pull_requests(offline=offline, state="closed", max_items=500)

    # Filter to the range: use tag dates if tags look like version strings, else parse as ISO dates
    prs_in_range = _filter_to_range(prs, from_ref, to_ref, offline=offline)
    log.info("%d PRs in range %s → %s", len(prs_in_range), from_ref, to_ref)

    log.info("Filtering noise…")
    filter_log = filter_prs(prs_in_range)

    log.info("Grouping by category…")
    groups = group_prs(filter_log.kept)
    for cat, items in groups.items():
        log.info("  %s: %d", cat.value, len(items))

    log.info("Writing release notes (dry_run=%s)…", dry_run)
    version_range = f"{from_ref} → {to_ref}"
    notes = write_release_notes(groups, version_range=version_range, dry_run=dry_run)

    # Accuracy check against real published notes (skipped if releases not cached)
    try:
        releases = fetch_releases(offline=offline)
    except FileNotFoundError:
        log.warning("No releases snapshot — skipping accuracy check (run fetch-snapshot to enable)")
        releases = []
    generated_text = _notes_to_text(notes)
    accuracy = compare(releases, to_ref, generated_text)

    slug = f"{from_ref.lstrip('v')}_{to_ref.lstrip('v')}".replace(".", "-")
    out_dir = DEMO_DIR if dry_run else OUT_DIR
    md_customer = out_dir / f"release_notes_customer_{slug}.md"
    md_internal = out_dir / f"release_notes_internal_{slug}.md"

    _write_customer(md_customer, notes, filter_log, accuracy, dry_run)
    _write_internal(md_internal, notes, filter_log, accuracy, dry_run)

    log.info("Output:\n  %s\n  %s", md_customer, md_internal)


def date_range(from_ref: str, to_ref: str) -> tuple[datetime, datetime] | None:
    """
    The range two ISO dates or times stand for, as [start, end) in UTC, or None
    if either is not a date (then they are version tags).

    A bare date is a whole day in UTC: "--to 2026-12-10" includes everything
    merged on Dec 10, not only what was merged by midnight at its start. A time
    keeps the offset it was given ("2026-12-10T18:00+02:00" is 16:00 UTC); a
    time with no offset is read as UTC. An end time is included.
    """
    try:
        start = datetime.fromisoformat(from_ref)
        end = datetime.fromisoformat(to_ref)
    except ValueError:
        return None
    start, end = (m if m.tzinfo else m.replace(tzinfo=timezone.utc) for m in (start, end))
    end += timedelta(days=1) if _DATE_ONLY.match(to_ref) else timedelta(microseconds=1)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def _filter_to_range(prs: list[dict], from_ref: str, to_ref: str, offline: bool) -> list[dict]:
    dates = date_range(from_ref, to_ref)
    if dates:
        from_dt, to_dt = dates
        return [
            p for p in prs
            if p.get("merged_at") and
            from_dt <= datetime.fromisoformat(p["merged_at"].replace("Z", "+00:00")) < to_dt
        ]

    # Refs are version tags — resolve dates from the releases list
    try:
        releases = fetch_releases(offline=offline)
    except FileNotFoundError:
        log.warning("No releases snapshot — returning all closed PRs (run fetch-snapshot to fix)")
        return prs

    tag_dates: dict[str, datetime] = {}
    for r in releases:
        tag = r.get("tag_name", "")
        pub = r.get("published_at")
        if tag and pub:
            tag_dates[tag] = datetime.fromisoformat(pub.replace("Z", "+00:00"))

    from_dt = tag_dates.get(from_ref)
    to_dt = tag_dates.get(to_ref)

    if not from_dt or not to_dt:
        log.warning("Could not resolve tag dates for %s or %s — returning all closed PRs", from_ref, to_ref)
        return prs

    return [
        p for p in prs
        if p.get("merged_at") and
        from_dt <= datetime.fromisoformat(p["merged_at"].replace("Z", "+00:00")) <= to_dt
    ]


def _notes_to_text(notes: ReleaseNotes) -> str:
    return "\n".join(
        f"#{item.pr_number} {item.summary} {item.pr_url}"
        for item in notes.changes
    )


def _write_customer(path: Path, notes: ReleaseNotes, filter_log, accuracy, dry_run=False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# Release Notes — {notes.version_range}",
        f"\n> **Data source:** trufflesecurity/trufflehog (public GitHub)  ",
        f"> Generated by [engineering-ops-ai-workflows]({PORTFOLIO_REPO_URL}) (portfolio project)\n",
        *([DEMO_BANNER] if dry_run else []),
        notes.customer_intro + "\n",
    ]

    order = [ChangeCategory.breaking, ChangeCategory.new, ChangeCategory.improved, ChangeCategory.fixed]
    for cat in order:
        items = [c for c in notes.changes if c.category == cat]
        if items:
            lines.append(f"## {cat.value}\n")
            for item in items:
                lines.append(f"- {item.summary} ([#{item.pr_number}]({item.pr_url}))")
            lines.append("")

    if filter_log.dropped:
        lines += [
            "\n## Filtered Out (not customer-facing)\n",
            f"_{len(filter_log.dropped)} PRs were filtered: CI, refactors, dependency bumps, etc._\n",
        ]

    if accuracy:
        lines.append(accuracy.as_markdown())

    path.write_text("\n".join(lines) + "\n")
    log.info("Customer release notes → %s", path)


def _write_internal(path: Path, notes: ReleaseNotes, filter_log, accuracy, dry_run=False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# Internal Release Notes — {notes.version_range} (CS & Sales)",
        f"\n> **Data source:** trufflesecurity/trufflehog (public GitHub)  ",
        f"> Generated by [engineering-ops-ai-workflows]({PORTFOLIO_REPO_URL}) (portfolio project)\n",
        *([DEMO_BANNER] if dry_run else []),
        "## Summary for CS & Sales\n",
        notes.internal_summary + "\n",
    ]

    if notes.known_limitations:
        lines += ["## Known Limitations\n", notes.known_limitations + "\n"]

    lines.append("## Change Details\n")
    for item in notes.changes:
        lines += [
            f"### [{item.category.value}] PR #{item.pr_number}",
            f"**Customer line:** {item.summary}  ",
            f"**What to tell customers:** {item.internal_note}  ",
            f"**Link:** {item.pr_url}\n",
        ]

    if accuracy:
        lines.append(accuracy.as_markdown())

    path.write_text("\n".join(lines) + "\n")
    log.info("Internal release notes → %s", path)
