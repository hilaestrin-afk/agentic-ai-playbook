from __future__ import annotations

from tests.factories import make_pr
from release_notes.filter import filter_prs


def test_keeps_feature_pr():
    pr = make_pr(title="Add support for GitLab CI detector")
    result = filter_prs([pr])
    assert len(result.kept) == 1
    assert len(result.dropped) == 0


def test_drops_chore():
    pr = make_pr(title="chore: update changelog")
    result = filter_prs([pr])
    assert len(result.kept) == 0
    assert len(result.dropped) == 1


def test_drops_dependabot():
    pr = make_pr(title="Bump github.com/foo/bar from 1.0 to 1.1")
    result = filter_prs([pr])
    assert len(result.dropped) == 1


def test_drops_ci_pr():
    pr = make_pr(title="ci: fix flaky integration test")
    result = filter_prs([pr])
    assert len(result.dropped) == 1


def test_drops_by_label():
    pr = make_pr(title="Update error message", labels=["dependencies"])
    result = filter_prs([pr])
    assert len(result.dropped) == 1


def test_keeps_fix_pr():
    pr = make_pr(title="Fix false positive in AWS detector")
    result = filter_prs([pr])
    assert len(result.kept) == 1


def test_drops_refactor():
    pr = make_pr(title="Refactor detector registry")
    result = filter_prs([pr])
    assert len(result.dropped) == 1


def test_mixed_batch():
    prs = [
        make_pr(number=1, title="Add Stripe detector"),
        make_pr(number=2, title="chore: bump version"),
        make_pr(number=3, title="Fix credential validation bug"),
        make_pr(number=4, title="ci: add arm64 build"),
    ]
    result = filter_prs(prs)
    assert len(result.kept) == 2
    kept_numbers = {p["number"] for p in result.kept}
    assert kept_numbers == {1, 3}
