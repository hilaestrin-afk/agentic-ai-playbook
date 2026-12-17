from __future__ import annotations

import logging
from pathlib import Path

from common.config import DEMO_DIR
from common.github_client import fetch_issues, latest_activity, snapshot_exists
from .classifier import classify_batch
from .clusterer import cluster
from .scorer import score_themes
from .reporter import generate_theme_summaries, add_rationale, write_reports

log = logging.getLogger(__name__)

OUT_DIR = Path(__file__).parent / "examples"


def run(dry_run: bool = False, offline: bool = False, refresh: bool = False, max_issues: int = 200, batch_size: int = 1) -> None:
    if not refresh and not offline and snapshot_exists():
        log.info("Snapshot found — using cached data (pass --refresh to fetch live)")
        offline = True
    log.info("Fetching open issues (offline=%s, max=%d)…", offline, max_issues)
    issues = fetch_issues(offline=offline, state="open", max_items=max_issues)
    log.info("%d issues fetched", len(issues))

    log.info("Classifying issues (dry_run=%s, batch_size=%d)…", dry_run, batch_size)
    classifications = classify_batch(issues, dry_run=dry_run, batch_size=batch_size)

    needs_review_count = sum(1 for c in classifications if c.needs_review)
    log.info("Classified: %d total, %d flagged for review", len(classifications), needs_review_count)

    log.info("Clustering into themes…")
    themes = cluster(classifications, issues)
    log.info("%d themes identified", len(themes))

    log.info("Scoring themes…")
    themes = score_themes(
        themes, classifications, issues, now=latest_activity(issues) if offline else None
    )

    log.info("Generating theme summaries (dry_run=%s)…", dry_run)
    themes = generate_theme_summaries(themes, classifications, dry_run=dry_run)

    log.info("Adding rationale (dry_run=%s)…", dry_run)
    themes = add_rationale(themes, dry_run=dry_run)

    md_path, csv_path = write_reports(
        themes, classifications, issues, DEMO_DIR if dry_run else OUT_DIR, dry_run=dry_run
    )
    log.info("Done.\n  Markdown: %s\n  CSV:      %s", md_path, csv_path)
