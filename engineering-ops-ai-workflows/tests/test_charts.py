from html.parser import HTMLParser

from delivery_digest.charts import render_html
from delivery_digest.metrics import WeekMetrics


class _TagCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def _metrics():
    return WeekMetrics(
        prs_merged=1,
        median_cycle_hours=None,
        median_time_to_first_review_hours=None,
        stale_prs=0,
        aging_open_bugs=0,
        throughput_trend=1.0,
    )


def test_html_digest_escapes_untrusted_text_and_script_data():
    payload = '</script><img src=x onerror="alert(1)">'
    html = render_html(
        metrics=_metrics(),
        bottlenecks=[{
            "number": 12,
            "url": 'https://example.com/pull/12" onmouseover="alert(1)',
            "title": payload,
            "days_open": 3,
            "reason": payload,
        }],
        narrative_what_moved=payload,
        narrative_at_risk=payload,
        narrative_needs_decision=payload,
        repo="example/repo",
        days=7,
        report_date="2026-12-08",
    )

    parser = _TagCollector()
    parser.feed(html)
    assert not any(tag == "img" for tag, _ in parser.tags)
    assert all(
        "onerror" not in attrs and "onmouseover" not in attrs
        for _, attrs in parser.tags
    )
    assert any("href" in attrs for tag, attrs in parser.tags if tag == "a")
    assert "&lt;img" in html
    assert "\\u003c/script\\u003e" in html
    assert "\\u003cimg" in html


def test_html_digest_does_not_link_unsafe_url_schemes():
    html = render_html(
        metrics=_metrics(),
        bottlenecks=[{
            "number": 12,
            "url": "javascript:alert(1)",
            "title": "Unsafe link",
            "days_open": 3,
            "reason": "stale",
        }],
        narrative_what_moved="",
        narrative_at_risk="",
        narrative_needs_decision="",
        repo="example/repo",
        days=7,
        report_date="2026-12-08",
    )

    assert 'href="javascript:' not in html
    assert ">#12</td>" in html


def test_html_digest_shows_the_window_with_hours_and_time_zone():
    html = render_html(
        metrics=_metrics(),
        bottlenecks=[],
        narrative_what_moved="",
        narrative_at_risk="",
        narrative_needs_decision="",
        repo="example/repo",
        days=7,
        report_date="2026-12-19",
        window="2026-12-12 16:05 to 2026-12-19 16:05 UTC",
    )
    assert "7-day window, 2026-12-12 16:05 to 2026-12-19 16:05 UTC" in html
