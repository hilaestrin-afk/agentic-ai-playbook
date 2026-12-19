import csv
import json

import pytest

from feedback_triage.models import Theme
from feedback_triage import reporter


def _theme(theme_id: str) -> Theme:
    return Theme(
        theme_id=theme_id,
        label=f"Theme {theme_id}",
        issue_numbers=[1],
        unique_users=1,
        theme_summary="Existing representative summary",
        score=0.5,
    )


def test_summary_failure_is_visible_in_markdown_and_csv(tmp_path, monkeypatch):
    theme = _theme("theme-1")

    def fail_summary(**kwargs):
        raise RuntimeError("API rate limit exceeded")

    monkeypatch.setattr(reporter.llm_client, "call_structured", fail_summary)
    monkeypatch.setattr(
        reporter.llm_client, "call", lambda **kwargs: '[{"theme_id":"theme-1","rationale":"Wide reach."}]'
    )

    summarized = reporter.generate_theme_summaries([theme], [])
    updated = reporter.add_rationale(summarized)
    md_path, csv_path = reporter.write_reports(updated, [], [], tmp_path)

    markdown = md_path.read_text()
    assert "LLM GENERATION INCOMPLETE" in markdown
    assert "API rate limit exceeded" in markdown
    assert "Not generated; see LLM generation warnings." in markdown
    with csv_path.open(newline="") as stream:
        row = next(csv.DictReader(stream))
    assert "Theme summary generation failed" in row["generation_errors"]
    assert row["rationale"] == "Wide reach."


def test_missing_summary_still_gets_a_rationale_from_its_counts(monkeypatch):
    themes = [_theme("one"), _theme("two")]
    monkeypatch.setattr(
        reporter.llm_client,
        "call_structured",
        lambda **kwargs: reporter._ThemeSummaryList(
            summaries=[reporter._ThemeSummaryItem(theme_id="one", theme_summary="Shared pain")]
        ),
    )

    summarized = reporter.generate_theme_summaries(themes, [])
    assert summarized[0].theme_summary == "Shared pain"
    assert summarized[1].theme_summary == "Not generated; see LLM generation warnings."
    assert "no summary" in summarized[1].generation_errors[0]

    sent = {}

    def rationale(**kwargs):
        sent["payload"] = json.loads(kwargs["messages"][0]["content"])
        return '[{"theme_id":"one","rationale":"High impact."},{"theme_id":"two","rationale":"Few users."}]'

    monkeypatch.setattr(reporter.llm_client, "call", rationale)
    updated = reporter.add_rationale(summarized)
    assert [t.rationale for t in updated] == ["High impact.", "Few users."]
    # The missing summary is left out of the request, not sent as placeholder text
    assert sent["payload"][0]["theme_summary"] == "Shared pain"
    assert "theme_summary" not in sent["payload"][1]
    assert len(updated[1].generation_errors) == 1  # only the summary error


def test_missing_rationale_is_marked_for_that_theme(monkeypatch):
    themes = [_theme("one"), _theme("two")]
    monkeypatch.setattr(
        reporter.llm_client,
        "call_structured",
        lambda **kwargs: reporter._ThemeSummaryList(
            summaries=[
                reporter._ThemeSummaryItem(theme_id="one", theme_summary="Shared pain"),
                reporter._ThemeSummaryItem(theme_id="two", theme_summary="Another pain"),
            ]
        ),
    )
    summarized = reporter.generate_theme_summaries(themes, [])
    monkeypatch.setattr(
        reporter.llm_client,
        "call",
        lambda **kwargs: '[{"theme_id":"one","rationale":"High impact."}]',
    )

    updated = reporter.add_rationale(summarized)

    assert updated[0].rationale == "High impact."
    assert updated[1].rationale == "Not generated; see LLM generation warnings."
    assert "no rationale" in updated[1].generation_errors[-1]


def test_missing_rationale_is_visible_in_markdown_and_csv(tmp_path, monkeypatch):
    themes = [_theme("one"), _theme("two")]
    monkeypatch.setattr(
        reporter.llm_client,
        "call_structured",
        lambda **kwargs: reporter._ThemeSummaryList(
            summaries=[
                reporter._ThemeSummaryItem(theme_id="one", theme_summary="Shared pain"),
                reporter._ThemeSummaryItem(theme_id="two", theme_summary="Another pain"),
            ]
        ),
    )
    summarized = reporter.generate_theme_summaries(themes, [])
    monkeypatch.setattr(
        reporter.llm_client,
        "call",
        lambda **kwargs: '[{"theme_id":"one","rationale":"High impact."}]',
    )
    updated = reporter.add_rationale(summarized)

    md_path, csv_path = reporter.write_reports(updated, [], [], tmp_path)

    assert "no rationale" in md_path.read_text()
    with csv_path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert rows[0]["rationale"] == "High impact."
    assert "no rationale" in rows[1]["generation_errors"]


def test_duplicate_summaries_only_mark_ambiguous_theme(monkeypatch):
    themes = [_theme("one"), _theme("two")]
    monkeypatch.setattr(
        reporter.llm_client,
        "call_structured",
        lambda **kwargs: reporter._ThemeSummaryList(
            summaries=[
                reporter._ThemeSummaryItem(theme_id="one", theme_summary="First result"),
                reporter._ThemeSummaryItem(theme_id="one", theme_summary="Conflicting result"),
                reporter._ThemeSummaryItem(theme_id="two", theme_summary="Successful result"),
            ]
        ),
    )

    updated = reporter.generate_theme_summaries(themes, [])

    assert updated[0].theme_summary == "Not generated; see LLM generation warnings."
    assert "duplicate entries" in updated[0].generation_errors[0]
    assert updated[1].theme_summary == "Successful result"


def test_duplicate_rationales_only_mark_ambiguous_theme_and_report_it(
    tmp_path, monkeypatch
):
    themes = [_theme("one"), _theme("two")]
    monkeypatch.setattr(
        reporter.llm_client,
        "call_structured",
        lambda **kwargs: reporter._ThemeSummaryList(
            summaries=[
                reporter._ThemeSummaryItem(theme_id="one", theme_summary="Shared pain"),
                reporter._ThemeSummaryItem(theme_id="two", theme_summary="Another pain"),
            ]
        ),
    )
    summarized = reporter.generate_theme_summaries(themes, [])
    monkeypatch.setattr(
        reporter.llm_client,
        "call",
        lambda **kwargs: (
            '[{"theme_id":"one","rationale":"First."},'
            '{"theme_id":"one","rationale":"Duplicate."},'
            '{"theme_id":"two","rationale":"Successful rationale."}]'
        ),
    )

    updated = reporter.add_rationale(summarized)
    md_path, csv_path = reporter.write_reports(updated, [], [], tmp_path)

    assert "duplicate entries" in md_path.read_text()
    with csv_path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert "duplicate entries" in rows[0]["generation_errors"]
    assert rows[1]["rationale"] == "Successful rationale."


def test_rationale_failure_is_visible_in_report(tmp_path, monkeypatch):
    theme = _theme("theme-1")
    monkeypatch.setattr(
        reporter.llm_client,
        "call_structured",
        lambda **kwargs: reporter._ThemeSummaryList(
            summaries=[
                reporter._ThemeSummaryItem(theme_id="theme-1", theme_summary="Shared pain")
            ]
        ),
    )
    summarized = reporter.generate_theme_summaries([theme], [])

    def fail_rationale(**kwargs):
        raise RuntimeError("response timed out")

    monkeypatch.setattr(reporter.llm_client, "call", fail_rationale)
    updated = reporter.add_rationale(summarized)
    md_path, _ = reporter.write_reports(updated, [], [], tmp_path)

    markdown = md_path.read_text()
    assert "LLM GENERATION INCOMPLETE" in markdown
    assert "Rationale generation failed" in markdown
    assert "response timed out" in markdown


def _stub_llm(monkeypatch, themes, rationale_items):
    """Successful summaries for `themes`, and `rationale_items` as the rationale reply."""
    monkeypatch.setattr(
        reporter.llm_client,
        "call_structured",
        lambda **kwargs: reporter._ThemeSummaryList(
            summaries=[
                reporter._ThemeSummaryItem(theme_id=t.theme_id, theme_summary="LLM summary")
                for t in themes
            ]
        ),
    )
    monkeypatch.setattr(reporter.llm_client, "call", lambda **kwargs: json.dumps(rationale_items))


def test_themes_past_llm_limit_keep_summary_without_warnings(tmp_path, monkeypatch):
    limit = reporter.LLM_THEME_LIMIT
    themes = [_theme(f"t{i}") for i in range(limit + 3)]
    _stub_llm(
        monkeypatch,
        themes[:limit],
        [{"theme_id": t.theme_id, "rationale": "High impact."} for t in themes[:limit]],
    )

    updated = reporter.add_rationale(reporter.generate_theme_summaries(themes, []))
    md_path, _ = reporter.write_reports(updated, [], [], tmp_path)

    assert [t.theme_id for t in updated] == [t.theme_id for t in themes]
    assert all(t.theme_summary == "LLM summary" for t in updated[:limit])
    assert all(t.rationale == "High impact." for t in updated[:limit])
    assert all(t.theme_summary == "Existing representative summary" for t in updated[limit:])
    assert all(t.rationale == "" for t in updated[limit:])
    assert not any(t.generation_errors for t in updated)
    markdown = md_path.read_text()
    assert "LLM GENERATION INCOMPLETE" not in markdown
    assert markdown.count(f"Only the top {limit} of {limit + 3} themes") == 1


def test_failed_summaries_leave_themes_past_limit_untouched(monkeypatch):
    limit = reporter.LLM_THEME_LIMIT
    themes = [_theme(f"t{i}") for i in range(limit + 1)]

    def fail_summary(**kwargs):
        raise RuntimeError("API rate limit exceeded")

    monkeypatch.setattr(reporter.llm_client, "call_structured", fail_summary)

    updated = reporter.add_rationale(reporter.generate_theme_summaries(themes, []))

    assert all(t.generation_errors for t in updated[:limit])
    assert updated[limit] == themes[limit]


@pytest.mark.parametrize("bad_item", [{"rationale": "No id"}, {"theme_id": 7}, "not an object"])
def test_malformed_rationale_item_keeps_valid_ones(monkeypatch, bad_item):
    themes = [_theme("one"), _theme("two"), _theme("three")]
    _stub_llm(monkeypatch, themes, [
        {"theme_id": "one", "rationale": "First."},
        bad_item,
        {"theme_id": "three", "rationale": "Third."},
    ])

    updated = reporter.add_rationale(reporter.generate_theme_summaries(themes, []))

    assert [updated[0].rationale, updated[2].rationale] == ["First.", "Third."]
    assert not updated[0].generation_errors and not updated[2].generation_errors
    assert "no rationale" in updated[1].generation_errors[0]


def test_escalated_theme_is_marked_in_markdown_and_csv(tmp_path):
    critical = _theme("critical").model_copy(update={"critical_issues": [1], "score": 0.01})
    themes = reporter.add_rationale([critical, _theme("other")], dry_run=True)
    issues = [{"number": 1, "html_url": "https://github.com/o/r/issues/1"}]

    md_path, csv_path = reporter.write_reports(themes, [], issues, tmp_path)

    markdown = md_path.read_text()
    assert "1 theme(s) contain an issue classified as critical" in markdown
    assert "**Escalated, critical issues:** [#1](https://github.com/o/r/issues/1)" in markdown
    assert markdown.count("**Escalated, critical issues:**") == 1
    with csv_path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert [(r["escalated"], r["critical_issues"]) for r in rows] == [("True", "1"), ("False", "")]


def test_failed_summary_call_keeps_all_top_rationales(monkeypatch):
    limit = reporter.LLM_THEME_LIMIT
    themes = [_theme(f"t{i}") for i in range(limit)]

    def fail_summary(**kwargs):
        raise RuntimeError("API rate limit exceeded")

    monkeypatch.setattr(reporter.llm_client, "call_structured", fail_summary)
    monkeypatch.setattr(reporter.llm_client, "call", lambda **kwargs: json.dumps(
        [{"theme_id": t.theme_id, "rationale": "Kept."} for t in themes]
    ))

    updated = reporter.add_rationale(reporter.generate_theme_summaries(themes, []))

    assert all(t.rationale == "Kept." for t in updated)
    assert all(t.theme_summary == reporter._NOT_GENERATED for t in updated)


@pytest.mark.parametrize("reply", [
    '```json [{"theme_id":"one","rationale":"Kept."}]```',
    '```[{"theme_id":"one","rationale":"Kept."}]```',
    '```JSON\n[{"theme_id":"one","rationale":"Kept."}]\n```',
    '```json\n[{"theme_id":"one","rationale":"Kept."}]\n```',
    '[{"theme_id":"one","rationale":"Kept."}]',
])
def test_rationale_reply_is_read_with_or_without_a_code_fence(monkeypatch, reply):
    themes = [_theme("one")]
    _stub_llm(monkeypatch, themes, [])
    monkeypatch.setattr(reporter.llm_client, "call", lambda **kwargs: reply)

    updated = reporter.add_rationale(reporter.generate_theme_summaries(themes, []))

    assert updated[0].rationale == "Kept."
    assert not updated[0].generation_errors


def test_long_error_is_shortened_and_listed_once(tmp_path, monkeypatch):
    themes = [_theme(f"t{i}") for i in range(5)]
    long_error = "validation failed\n" + "field required\n" * 40

    def fail(**kwargs):
        raise ValueError(long_error)

    monkeypatch.setattr(reporter.llm_client, "call_structured", fail)
    monkeypatch.setattr(reporter.llm_client, "call", fail)

    updated = reporter.add_rationale(reporter.generate_theme_summaries(themes, []))
    md_path, _ = reporter.write_reports(updated, [], [], tmp_path)
    markdown = md_path.read_text()

    warnings = markdown.split("## LLM Generation Warnings")[1].split("## Prioritized")[0]
    lines = [line for line in warnings.splitlines() if line.startswith("- ")]
    assert len(lines) == 2  # one for the summaries, one for the rationales
    assert all(line.endswith("(5 themes)") for line in lines)
    assert all(len(line) < reporter._ERROR_LIMIT + 60 for line in lines)
    assert "ValueError: validation failed field required" in lines[0]
    assert "…" in lines[0]


def test_titles_cannot_break_the_review_table(tmp_path):
    from feedback_triage.models import IssueClassification, IssueType, Severity
    flagged = IssueClassification(
        issue_number=7, issue_type=IssueType.bug, product_area="cli", severity=Severity.low,
        one_line_summary="x", confidence=0.2, needs_review=True,
    )
    issue = {"number": 7, "title": "Crash | when [x]", "html_url": "https://example.com/7"}
    md_path, _ = reporter.write_reports([], [flagged], [issue], tmp_path)
    row = next(l for l in md_path.read_text().splitlines() if l.startswith("| [#7]"))
    assert r"Crash \| when \[x\]" in row
