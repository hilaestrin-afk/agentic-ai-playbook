import logging
import click

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")


@click.group()
def cli() -> None:
    """Engineering Ops AI Workflows — ops <command> --help for details."""


@cli.command("digest")
@click.option(
    "--days", default=7, show_default=True, type=click.IntRange(min=1),
    help="Activity window in days. The trend compares per-week rates, so any length works.",
)
@click.option("--dry-run", is_flag=True, help="Skip LLM calls; use stub output.")
@click.option("--offline", is_flag=True, help="Force cached snapshot; no network.")
@click.option("--refresh", is_flag=True, help="Force live API fetch even if snapshot exists.")
def digest_cmd(days: int, dry_run: bool, offline: bool, refresh: bool) -> None:
    """Weekly delivery digest for leadership."""
    from delivery_digest.cli import run
    run(days=days, dry_run=dry_run, offline=offline, refresh=refresh)


@cli.command("release-notes")
@click.option(
    "--from", "from_ref", required=True,
    help="Start tag, or ISO date (a whole day in UTC) or date and time with offset, e.g. 2026-12-10T18:00+02:00.",
)
@click.option(
    "--to", "to_ref", required=True,
    help="End tag, or ISO date (the whole day is included, UTC) or date and time with offset.",
)
@click.option("--dry-run", is_flag=True)
@click.option("--offline", is_flag=True)
@click.option("--refresh", is_flag=True, help="Force live API fetch even if snapshot exists.")
def release_notes_cmd(from_ref: str, to_ref: str, dry_run: bool, offline: bool, refresh: bool) -> None:
    """Generate customer-facing and internal release notes."""
    from release_notes.cli import run
    run(from_ref=from_ref, to_ref=to_ref, dry_run=dry_run, offline=offline, refresh=refresh)


@cli.command("triage")
@click.option("--dry-run", is_flag=True)
@click.option("--offline", is_flag=True)
@click.option("--refresh", is_flag=True, help="Force live API fetch even if snapshot exists.")
@click.option("--max-issues", default=200, show_default=True)
@click.option(
    "--batch-size", default=1, show_default=True,
    help="Issues per classification call. 1=per-issue; 10–20=batch (~10-20× fewer calls).",
)
def triage_cmd(dry_run: bool, offline: bool, refresh: bool, max_issues: int, batch_size: int) -> None:
    """Classify and prioritise open feedback and issues."""
    from feedback_triage.cli import run
    run(dry_run=dry_run, offline=offline, refresh=refresh, max_issues=max_issues, batch_size=batch_size)
