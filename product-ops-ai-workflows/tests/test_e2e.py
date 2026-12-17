"""
End-to-end test: runs all three tools in --offline + --dry-run mode.
Requires the committed snapshot files in data/trufflehog_snapshot/.
If snapshot is absent, the test is skipped.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

import common.llm_client


@pytest.fixture(autouse=True)
def _no_llm(monkeypatch):
    """The demo must never reach the LLM client, whatever keys are set."""
    def fail():
        raise AssertionError("demo mode tried to call the LLM")

    monkeypatch.setattr(common.llm_client, "_get_client", fail)


SNAPSHOT_DIR = Path(__file__).parent.parent / "data" / "trufflehog_snapshot"
_HAS_SNAPSHOT = (SNAPSHOT_DIR / "issues_open.json").exists()


@pytest.mark.skipif(not _HAS_SNAPSHOT, reason="No snapshot — run `make fetch-snapshot` first")
def test_digest_offline_dryrun(tmp_path, monkeypatch):
    # Redirect output to tmp_path
    import delivery_digest.cli as dcli
    monkeypatch.setattr(dcli, "DEMO_DIR", tmp_path)

    dcli.run(days=7, dry_run=True, offline=True)

    md_files = list(tmp_path.glob("digest_*.md"))
    html_files = list(tmp_path.glob("digest_*.html"))
    assert md_files, "No markdown digest generated"
    assert html_files, "No HTML digest generated"
    content = md_files[0].read_text()
    assert "Weekly Delivery Digest" in content
    assert "Demo mode" in content
    # Measured from the snapshot's own date, so this holds however old the snapshot gets
    assert "No PRs merged in this window" not in content


@pytest.mark.skipif(not _HAS_SNAPSHOT, reason="No snapshot — run `make fetch-snapshot` first")
def test_triage_offline_dryrun(tmp_path, monkeypatch):
    import feedback_triage.cli as tcli
    monkeypatch.setattr(tcli, "DEMO_DIR", tmp_path)

    tcli.run(dry_run=True, offline=True, max_issues=20)

    md_files = list(tmp_path.glob("triage_report.md"))
    csv_files = list(tmp_path.glob("triage_report.csv"))
    assert md_files, "No triage markdown generated"
    assert csv_files, "No triage CSV generated"
    content = md_files[0].read_text()
    assert "Demo mode" in content
    assert content.count("\n### ") > 1, "Demo should show several themes"


@pytest.mark.skipif(not _HAS_SNAPSHOT, reason="No snapshot — run `make fetch-snapshot` first")
def test_release_notes_offline_dryrun(tmp_path, monkeypatch):
    import release_notes.cli as rcli
    monkeypatch.setattr(rcli, "DEMO_DIR", tmp_path)

    rcli.run(from_ref="v3.99.9", to_ref="v3.100.1", dry_run=True, offline=True)

    md_files = list(tmp_path.glob("release_notes_customer_*.md"))
    assert md_files, "No customer release notes generated"
    content = md_files[0].read_text()
    assert "Demo mode" in content
    assert "/pull/5484" in content
