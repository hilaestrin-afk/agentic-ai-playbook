# Engineering Ops AI Workflows

[![CI](https://github.com/hilaestrin-afk/engineering-ops-ai-workflows/actions/workflows/ci.yml/badge.svg)](https://github.com/hilaestrin-afk/engineering-ops-ai-workflows/actions/workflows/ci.yml)

R&D teams lose time to manual status reporting, release notes and feedback triage. This repo contains working examples of internal tools I'd build to reduce that work. The tools use Claude for understanding text and writing prose; all counting, scoring and filtering is plain, deterministic Python.

I'm a Product Operations / Technical PM lead building AI-assisted tools for engineering workflows. **This is a personal portfolio project, not work from a past employer.**

## What's here

[engineering-ops-ai-workflows/](engineering-ops-ai-workflows/) contains three independent tools that run on real public data from [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog):

| Tool | What it does | Example output |
|------|--------------|----------------|
| **Weekly Delivery Digest** | Computes PR cycle time, stale counts, and pending review requests; writes a leadership narrative with links | [Digest](engineering-ops-ai-workflows/delivery_digest/examples/digest_2026-12-19.md) |
| **Release Notes Generator** | Filters noise PRs, groups by category, writes customer-facing and internal CS/Sales versions | [Customer](engineering-ops-ai-workflows/release_notes/examples/release_notes_customer_3-99-9_3-100-1.md), [internal](engineering-ops-ai-workflows/release_notes/examples/release_notes_internal_3-99-9_3-100-1.md) |
| **Feedback Triage** | Classifies open issues, clusters into themes, scores by frequency × severity × recency, and lists critical issues first | [Triage report](engineering-ops-ai-workflows/feedback_triage/examples/triage_report.md) |

CI runs the tests and the no-key demo on every pull request and every push to `main`.

## Example: from the weekly digest

> | Metric | Value |
> |--------|-------|
> | PRs merged | 11 |
> | Median cycle time | 43.4 h |
> | Median time to first review (11 of 11 merged PRs) | 15.3 h |
> | Stale open PRs (7+ days no activity) | 321 |
> | Aging open bugs (14+ days) | 100 |
> | Throughput trend | 0.75× (11.0 PRs merged per week in this window vs. 14.8 per week over the last 4 weeks) |

Excerpt from the [19 December digest](engineering-ops-ai-workflows/delivery_digest/examples/digest_2026-12-19.md), 7 days of public trufflehog activity. It was made without an API key, so no AI was called: the numbers, tables and links are real, and simple rules stand in for the AI-written summary. A separate script recounts every number from the saved data, and all 9 checks match.

### Found and fixed: the 3 December digest

The earlier [3 December digest](engineering-ops-ai-workflows/delivery_digest/examples/digest_2026-12-03.md) is kept as it was. When it was made, the tool fetched at most 200 open PRs, while GitHub showed 354 open. Its stale PR count, bottleneck list and reviewer figures are therefore too low, and nothing in the report said so. The tool now fetches every open PR, notes in the report when saved data looks cut off, and comes with a script that recounts a digest from the raw data. The 19 December run fetched 369 open PRs, the same number GitHub shows.

## Why workflows, not agents

These tools are fixed pipelines with LLM steps, not autonomous agents. Code handles counting, dates, filtering and scoring, because those steps need to be testable and easy to audit. The LLM only classifies free text and writes readable output. That makes the tools easier to trust, cheaper to run and simpler to hand off to a team.

## Try the dry-run demo

No API key is needed, and the demo itself makes no network calls. It runs all three tools on the committed data snapshot (requires Python 3.11+):

```bash
cd engineering-ops-ai-workflows
pip install -e ".[dev]"
make demo
```

Reports are written to `engineering-ops-ai-workflows/demo_output/`. The data, metrics and scoring are real; simple rules stand in for the text Claude would write. The release notes and triage examples above contain text written by Claude; the 19 December digest was made in the same no-key mode as the demo.

## What I learned

Coming from technical project management, I wanted to explore how AI could reduce the manual effort involved in R&D reporting. One of my key learnings was identifying which parts of a workflow benefit from an LLM and which require deterministic logic to remain reliable and measurable.

A later code review showed that deterministic isn't the same as right: a number can be computed exactly and still mislead. The four fixes it led to are now [rules the numbers follow](engineering-ops-ai-workflows/README.md#rules-the-numbers-follow).

## Rolling it out

[How I'd roll this out in an R&D org](engineering-ops-ai-workflows/README.md#how-id-roll-this-out-in-an-rd-org) covers data sources, a one-team pilot, proposed success targets, risks and ownership. It is a plan, not a record of a completed rollout.

## License

[MIT](LICENSE). Free to use, change and share, including at work.
