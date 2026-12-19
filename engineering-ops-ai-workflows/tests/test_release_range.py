"""A release-notes range given as dates means whole days, and a time keeps its own offset."""
from __future__ import annotations

from datetime import datetime, timezone

from release_notes.cli import _filter_to_range, date_range


def _merged(number: int, at: str) -> dict:
    return {"number": number, "merged_at": at}


PRS = [
    _merged(1, "2026-11-30T23:59:00Z"),
    _merged(2, "2026-12-01T00:00:00Z"),
    _merged(3, "2026-12-10T09:00:00Z"),
    _merged(4, "2026-12-10T23:59:00Z"),
    _merged(5, "2026-12-11T00:00:00Z"),
]


def _numbers(prs: list[dict]) -> list[int]:
    return [p["number"] for p in prs]


def test_an_end_date_includes_the_whole_day():
    # Before the fix, --to 2026-12-10 stopped at midnight at the start of Dec 10 and dropped #3 and #4
    assert _numbers(_filter_to_range(PRS, "2026-12-01", "2026-12-10", offline=True)) == [2, 3, 4]


def test_a_time_keeps_the_offset_it_was_given():
    # 18:00 in Tel Aviv (+02:00) is 16:00 UTC, so a merge at 09:00 UTC is before it
    start, end = date_range("2026-12-10T08:00+02:00", "2026-12-10T18:00+02:00")
    assert start == datetime(2026, 12, 10, 6, 0, tzinfo=timezone.utc)
    assert _numbers(_filter_to_range(PRS, "2026-12-10T08:00+02:00", "2026-12-10T18:00+02:00", offline=True)) == [3]


def test_a_time_with_no_offset_is_utc_and_an_end_time_is_included():
    assert _numbers(_filter_to_range(PRS, "2026-12-10T09:00", "2026-12-10T23:59", offline=True)) == [3, 4]


def test_version_tags_are_not_dates():
    assert date_range("v3.99.9", "v3.100.1") is None
    assert date_range("3.99.9", "3.100.1") is None
