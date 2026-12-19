from __future__ import annotations

from delivery_digest.bottlenecks import pending_review_requests
from tests.factories import make_pr


def _open(number: int, reviewers: list[str]) -> dict:
    pr = make_pr(number=number, state="open")
    pr.update(state="open", merged_at=None, requested_reviewers=[{"login": r} for r in reviewers])
    return pr


def test_pending_review_requests_counts_open_prs_per_requested_reviewer():
    closed = make_pr(number=9)
    closed["requested_reviewers"] = [{"login": "ana"}]  # closed PRs don't count
    prs = [_open(1, ["ana", "ben"]), _open(2, ["ana"]), _open(3, []), closed]

    assert pending_review_requests(prs) == [
        {"login": "ana", "pending_requests": 2, "prs": [1, 2]},
        {"login": "ben", "pending_requests": 1, "prs": [1]},
    ]
