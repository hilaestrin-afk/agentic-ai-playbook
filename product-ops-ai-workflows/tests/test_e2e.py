"""
End-to-end test: runs all three tools in --offline + --dry-run mode.
Requires the committed snapshot files in data/trufflehog_snapshot/.
If snapshot is absent, the test is skipped.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

SNAPSHOT_DIR = Path(__file__).parent.parent / "data" / "trufflehog_snapshot"
_HAS_SNAPSHOT = (SNAPSHOT_DIR / "issues_open.json").exists()


@pytest.mark.skipif(not _HAS_SNAPSHOT, reason="No snapshot — run `make fetch-snapshot` first")
def test_digest_offline_dryrun(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    # Redirect output to tmp_path
    import delivery_digest.cli as dcli
    monkeypatch.setattr(dcli, "OUT_DIR", tmp_path)

    dcli.run(days=7, dry_run=True, offline=True)

    md_files = list(tmp_path.glob("digest_*.md"))
    html_files = list(tmp_path.glob("digest_*.html"))
    assert md_files, "No markdown digest generated"
    assert html_files, "No HTML digest generated"
    content = md_files[0].read_text()
    assert "Weekly Delivery Digest" in content
    assert "dry-run" in content.lower()


@pytest.mark.skipif(not _HAS_SNAPSHOT, reason="No snapshot — run `make fetch-snapshot` first")
def test_triage_offline_dryrun(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    import feedback_triage.cli as tcli
    monkeypatch.setattr(tcli, "OUT_DIR", tmp_path)

    tcli.run(dry_run=True, offline=True, max_issues=20)

    md_files = list(tmp_path.glob("triage_report.md"))
    csv_files = list(tmp_path.glob("triage_report.csv"))
    assert md_files, "No triage markdown generated"
    assert csv_files, "No triage CSV generated"


@pytest.mark.skipif(not _HAS_SNAPSHOT, reason="No snapshot — run `make fetch-snapshot` first")
def test_release_notes_offline_dryrun(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    import release_notes.cli as rcli
    monkeypatch.setattr(rcli, "OUT_DIR", tmp_path)

    # Use date range known to exist in any snapshot
    rcli.run(from_ref="2024-01-01", to_ref="2025-12-31", dry_run=True, offline=True)

    md_files = list(tmp_path.glob("release_notes_customer_*.md"))
    assert md_files, "No customer release notes generated"
