"""The recount script must accept the committed example and catch wrong numbers."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / "delivery_digest" / "examples" / "digest_2026-12-03.md"


def _check(path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_digest.py"), str(path)],
        capture_output=True, text=True,
    )


def test_committed_example_matches_the_saved_data():
    result = _check(EXAMPLE)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "8 of 8 checks match" in result.stdout


def test_each_example_is_recounted_from_the_snapshot_of_its_date():
    """With no --data, the 19 December example must be read against its own snapshot."""
    result = _check(ROOT / "delivery_digest" / "examples" / "digest_2026-12-19.md")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "as of 2026-12-19" in result.stdout
    assert "9 of 9 checks match" in result.stdout


@pytest.mark.parametrize("right, wrong, flagged", [
    ("| PRs merged | 8 |", "| PRs merged | 9 |", "PRs merged"),
    ("| Median cycle time | 21.5 h |", "| Median cycle time | 12.5 h |", "Median cycle time"),
    ("| 167 |", "| 176 |", "Stale open PRs"),
    ("| Aging open bugs (14+ days) | 101 |", "| Aging open bugs (14+ days) | 100 |", "Aging open bugs"),
    ("| 0.82×", "| 1.82×", "Throughput trend"),
    ("(#5636)", "(#5637)", "Merged PR list"),
    ("| 1375 | stale |", "| 1300 | stale |", "Bottlenecks"),
    ("| @camgunz | 2 |", "| @camgunz | 3 |", "Pending review requests"),
])
def test_a_wrong_number_is_flagged(tmp_path, right, wrong, flagged):
    text = EXAMPLE.read_text()
    assert text.count(right) == 1
    changed = tmp_path / "digest.md"
    changed.write_text(text.replace(right, wrong))

    result = _check(changed)

    assert result.returncode == 1
    mismatches = [l for l in result.stdout.splitlines() if "MISMATCH" in l]
    assert len(mismatches) == 1 and flagged in mismatches[0]


def test_an_invented_number_in_the_summary_is_listed(tmp_path):
    changed = tmp_path / "digest.md"
    changed.write_text(EXAMPLE.read_text().replace("**What moved:**", "**What moved:** 4321 users.", 1))
    assert "4321:" in _check(changed).stdout


def test_a_digest_that_gives_its_window_end_is_recounted_at_that_moment(tmp_path):
    """Newer digests say when the window ends, so the check doesn't have to guess the hour."""
    example = ROOT / "delivery_digest" / "examples" / "digest_2026-12-19.md"
    old = "> **Window:** 7 days to 2026-12-19  "
    text = example.read_text()
    assert text.count(old) == 1
    data = ["--data", str(ROOT / "data" / "trufflehog_snapshot_2026-12-19")]

    exact = tmp_path / "digest_2026-12-19.md"
    exact.write_text(text.replace(old, "> **Window:** 7 days, 2026-12-12 16:05 to 2026-12-19 16:05 UTC  "))
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_digest.py"), str(exact), *data],
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "as of 2026-12-19 16:05 UTC" in result.stdout

    # Seven hours earlier, the same numbers no longer all match: the stated moment is used, not searched for
    early = tmp_path / "digest_2026-12-19_early.md"
    early.write_text(text.replace(old, "> **Window:** 7 days, 2026-12-12 09:00 to 2026-12-19 09:00 UTC  "))
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_digest.py"), str(early), *data],
        capture_output=True, text=True,
    )
    assert "as of 2026-12-19 09:00 UTC" in result.stdout
    assert result.returncode == 1
