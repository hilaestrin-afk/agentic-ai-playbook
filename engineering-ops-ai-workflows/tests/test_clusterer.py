from __future__ import annotations

from tests.factories import make_issue
from feedback_triage.models import IssueClassification, IssueType, Severity
from feedback_triage.clusterer import cluster, MAX_THEME_SIZE, _sub_cluster, _jaccard, _keywords


def _cls(number, itype=IssueType.bug, area="detectors", summary="test issue"):
    return IssueClassification(
        issue_number=number,
        issue_type=itype,
        product_area=area,
        severity=Severity.medium,
        one_line_summary=summary,
        confidence=0.9,
    )


def test_groups_same_type_and_area():
    cls = [_cls(1), _cls(2), _cls(3)]
    issues = [make_issue(i) for i in [1, 2, 3]]
    themes = cluster(cls, issues)
    assert len(themes) == 1
    assert len(themes[0].issue_numbers) == 3


def test_separates_different_areas():
    cls = [
        _cls(1, area="detectors"),
        _cls(2, area="CI/CD integration"),
    ]
    issues = [make_issue(i) for i in [1, 2]]
    themes = cluster(cls, issues)
    assert len(themes) == 2


def test_needs_review_excluded():
    c = _cls(1)
    c.needs_review = True
    cls = [c, _cls(2)]
    issues = [make_issue(i) for i in [1, 2]]
    themes = cluster(cls, issues)
    assert all(1 not in t.issue_numbers for t in themes)
    assert any(2 in t.issue_numbers for t in themes)


def test_unique_user_count():
    cls = [_cls(1), _cls(2), _cls(3)]
    issues = [
        make_issue(1, user_login="alice"),
        make_issue(2, user_login="alice"),
        make_issue(3, user_login="bob"),
    ]
    themes = cluster(cls, issues)
    assert themes[0].unique_users == 2


def test_empty_input():
    assert cluster([], []) == []


def test_top_issue_titles_populated():
    cls = [_cls(i, summary=f"issue {i} summary") for i in [1, 2, 3]]
    issues = [make_issue(i, title=f"Issue {i} title") for i in [1, 2, 3]]
    themes = cluster(cls, issues)
    assert themes[0].top_issue_titles == ["Issue 1 title", "Issue 2 title", "Issue 3 title"]


def test_large_group_is_split():
    # 20 issues with diverse summaries — should produce multiple sub-themes
    summaries = [
        "AWS S3 scanner fails on large buckets",
        "S3 access denied error not handled",
        "Azure blob storage detector missing",
        "GCP storage bucket scan incomplete",
        "Docker container scanning broken",
        "Docker image layer skipped",
        "Kubernetes secret detection fails",
        "K8s config scanning slow",
        "GitHub Actions token not detected",
        "GitLab CI pipeline secret missed",
        "PyPI token regex too narrow",
        "npm package credentials skipped",
        "timeout during scan very slow",
        "scan performance degraded large repo",
        "output format JSON parsing error",
        "CSV report missing fields broken",
        "false positive for test credentials",
        "test fixture token flagged false",
        "Windows binary crash on startup",
        "macOS arm64 build fails",
    ]
    cls = [_cls(i, summary=summaries[i - 1]) for i in range(1, 21)]
    issues = [make_issue(i) for i in range(1, 21)]
    themes = cluster(cls, issues, max_theme_size=MAX_THEME_SIZE)
    # Exact split, so a change to the clustering shows up here: only 5 with 8 and 17 with 18 group
    assert [t.issue_numbers for t in themes] == [
        [1], [2], [3], [4], [5, 8], [6], [7], [9], [10], [11], [12], [13], [14], [15], [16],
        [17, 18], [19], [20],
    ]


def test_similar_issues_stay_together():
    # Issues with strong keyword overlap should cluster together
    similar = [
        _cls(1, summary="AWS S3 scanner fails on access denied"),
        _cls(2, summary="S3 scanner access denied error not caught"),
        _cls(3, summary="AWS access denied when scanning S3 buckets"),
    ]
    unrelated = [
        _cls(4, summary="Docker container layer parsing broken"),
    ]
    cls = similar + unrelated
    issues = [make_issue(i) for i in [1, 2, 3, 4]]
    themes = cluster(cls, issues, max_theme_size=2)
    # The 3 similar issues should not all end up with the unrelated one in a single theme
    assert [t.issue_numbers for t in themes] == [[1, 2, 3], [4]]


def test_jaccard_symmetry():
    a = _keywords("AWS S3 scanner access denied")
    b = _keywords("S3 access denied scanner")
    assert _jaccard(a, b) == _jaccard(b, a)
    assert 0.0 <= _jaccard(a, b) <= 1.0


def test_jaccard_identical():
    a = _keywords("same text same text")
    assert _jaccard(a, a) == 1.0


def test_jaccard_disjoint():
    a = _keywords("apples oranges bananas")
    b = _keywords("dogs cats birds fish")
    assert _jaccard(a, b) == 0.0


def test_areas_differing_only_in_case_or_spacing_form_one_theme():
    cls = [_cls(1, area="Login"), _cls(2, area="login"), _cls(3, area=" Login "), _cls(4, area="Login")]
    issues = [make_issue(i) for i in [1, 2, 3, 4]]
    themes = cluster(cls, issues)
    assert len(themes) == 1
    assert themes[0].issue_numbers == [1, 2, 3, 4]
    assert themes[0].label == "Login — bug"  # the spelling used most


def test_theme_ids_are_unique():
    cls = [_cls(1, area="Login"), _cls(2, area="login"), _cls(3, area="Detectors"),
           _cls(4, area="detectors", itype=IssueType.feature_request)]
    themes = cluster(cls, [make_issue(i) for i in [1, 2, 3, 4]])
    ids = [t.theme_id for t in themes]
    assert len(ids) == len(set(ids)) == 3
