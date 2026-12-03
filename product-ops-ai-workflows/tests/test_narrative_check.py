from __future__ import annotations

from delivery_digest.narrative_check import check_narrative


def test_passes_when_all_numbers_in_payload():
    payload = {"prs_merged": 8, "stale_open_prs": 167, "aging_open_bugs": 101}
    result = check_narrative(["8 PRs merged, 167 stale PRs, 101 aging bugs"], payload)
    assert result.passed
    assert result.suspicious == []


def test_flags_number_not_in_payload():
    payload = {"prs_merged": 8}
    result = check_narrative(["8 PRs merged, 42 stale open PRs"], payload)
    assert not result.passed
    assert "42" in result.suspicious


def test_ignores_numbers_ten_and_under():
    # Small integers appear as ordinals / counts too often to be useful signal
    payload = {"prs_merged": 8}
    result = check_narrative(["8 PRs across 3 teams, 1 reviewer"], payload)
    assert result.passed


def test_multiple_suspicious_numbers():
    payload = {"prs_merged": 5}
    result = check_narrative(["5 PRs merged; 42 stale and 99 aging bugs"], payload)
    assert not result.passed
    assert set(result.suspicious) == {"42", "99"}


def test_number_in_nested_payload_passes():
    payload = {"metrics": {"stale_open_prs": 167}}
    result = check_narrative(["167 stale PRs demand attention"], payload)
    assert result.passed


def test_pr_number_in_payload_passes():
    payload = {"merged_prs": [{"number": 5636, "title": "Fix X"}]}
    result = check_narrative(["PR #5636 fixed a scan reliability issue"], payload)
    assert result.passed


def test_empty_narrative_passes():
    result = check_narrative(["", ""], {"prs_merged": 0})
    assert result.passed
