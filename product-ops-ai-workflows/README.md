# Product Ops AI Workflows

[![CI](https://github.com/hilaestrin-afk/agentic-ai-playbook/actions/workflows/ci.yml/badge.svg)](https://github.com/hilaestrin-afk/agentic-ai-playbook/actions/workflows/ci.yml)

**Personal portfolio project.** These are working examples of AI-native internal tools I'd build as a Product Operations / Technical PM lead. They are not from a past employer and do not represent production systems.

## What's here

Three independent tools that share a common module for GitHub data fetching and LLM calls. Each tool uses real public data from [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog), a developer security tool for secret scanning.

| Tool | Problem it solves | Output |
|------|-------------------|--------|
| [Weekly Delivery Digest](delivery_digest/) | Leadership needs visibility without asking engineers for status | Markdown + HTML digest with charts |
| [Release Notes Generator](release_notes/) | Engineers don't write notes; customer-facing teams don't know what's shipping | Customer-facing + internal CS/Sales notes |
| [Feedback Triage](feedback_triage/) | Bug reports and feature requests arrive scattered and unprioritized | Prioritized Markdown report + Jira-importable CSV |

## Data source

All example output was generated from the public GitHub activity of [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog). A snapshot of the fetched data is committed to `data/trufflehog_snapshot/` so the tools can run offline.

## Setup

```bash
# Requires Python 3.11+
pip install -e ".[dev]"
cp .env.example .env
# Edit .env: add ANTHROPIC_API_KEY and optionally GITHUB_TOKEN
```

## Usage

```bash
# Weekly delivery digest (last 7 days)
ops digest --days 7

# Release notes between two tags
ops release-notes --from v3.80 --to v3.81

# Feedback triage (open issues)
ops triage

# Any command with --dry-run --offline: no API key or network needed
ops digest --dry-run --offline
```

## Running tests

```bash
pytest tests/ -v
```

## Engineering principles

- **Deterministic / LLM boundary is strict.** Counting, scoring, filtering, grouping, and date math are plain Python. The LLM is used only for understanding text and writing prose.
- **Structured output everywhere.** Every LLM classification step uses Pydantic-validated JSON. Invalid output retries once, then routes to `needs_review`.
- **Offline-first.** GitHub responses are cached locally. Run with `--offline` to use the committed snapshot.
- **Cost-aware.** Token usage and cost estimate are logged on every LLM call.

## Project layout

```
common/           Shared GitHub client, LLM client, config
delivery_digest/  Tool 1: weekly metrics + leadership narrative
release_notes/    Tool 2: customer-facing + internal release notes
feedback_triage/  Tool 3: issue classification + prioritized themes
data/             Committed snapshot of real GitHub data
tests/            pytest suite (deterministic logic + e2e offline/dry-run)
.github/          CI workflow + weekly digest automation
```
