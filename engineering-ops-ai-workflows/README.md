# Engineering Ops AI Workflows

[![CI](https://github.com/hilaestrin-afk/engineering-ops-ai-workflows/actions/workflows/ci.yml/badge.svg)](https://github.com/hilaestrin-afk/engineering-ops-ai-workflows/actions/workflows/ci.yml)

**Personal portfolio project.** These are working examples of AI-assisted internal tools I'd build as a Product Operations / Technical PM lead. They are not from a past employer and do not represent production systems.

## What's here

Three independent tools that share a common module for GitHub data fetching and LLM calls. Each tool uses real public data from [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog), a developer security tool for secret scanning.

| Tool | Problem it solves | Output |
|------|-------------------|--------|
| [Weekly Delivery Digest](delivery_digest/) | Leadership needs visibility without asking engineers for status | Markdown + HTML digest with charts |
| [Release Notes Generator](release_notes/) | Engineers don't write notes; customer-facing teams don't know what's shipping | Customer-facing + internal CS/Sales notes |
| [Feedback Triage](feedback_triage/) | Bug reports and feature requests arrive scattered and unprioritized | Prioritized Markdown report + Jira-importable CSV |

## Data source

All example output was generated from the public GitHub activity of [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog). Snapshots of the fetched data are committed so the tools can run offline: `data/trufflehog_snapshot/` (3 December, used by the demo and the tests) and `data/trufflehog_snapshot_2026-12-19/` (19 December, the data behind the current digest example). The 19 December snapshot leaves out the text of each issue and PR (`body`): trufflehog is a secret scanner, so that text holds sample and leaked credentials, and the digest doesn't use it.

## Try the demo (no API key)

```bash
pip install -e ".[dev]"
make demo
```

This runs all three tools on the committed snapshot, with no network access and no cost. Reports are written to `demo_output/` (git-ignored).

| Real in the demo | Placeholder in the demo |
|------------------|-------------------------|
| GitHub data, metrics, bottlenecks, PR filtering, clustering, scoring | Anything Claude would write or classify: simple rules fill in, and every report says so |

Dates are measured from when the snapshot was taken, so the numbers don't change as it ages. For real Claude output, see the release notes and triage `examples/` folders. The 19 December digest example was made without an API key; to rebuild it exactly from its snapshot:

```bash
SNAPSHOT_DIR=data/trufflehog_snapshot_2026-12-19 ops digest --offline --dry-run
```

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
ops release-notes --from v3.99.9 --to v3.100.1

# ...or between two dates: whole days in UTC, the end day included
ops release-notes --from 2026-12-01 --to 2026-12-10

# Feedback triage (open issues)
ops triage

# Any command with --dry-run --offline: no API key or network needed
ops digest --dry-run --offline
```

## GitHub workflows

- **CI** runs the tests and the no-key demo on every pull request and push to `main`.
- **Delivery Digest** runs only when started by hand (Actions → Delivery Digest → Run workflow). The **dry run** box is ticked by default: the run fetches live data, builds the digest without AI (no key, no cost) and attaches it to the run. Untick it for a real run, which makes paid LLM calls and commits the digest to `digests/`; without an `ANTHROPIC_API_KEY` secret that run skips with a notice and still passes.

In a real team the digest would run on a weekly `schedule` trigger.

## Running tests

```bash
pytest tests/ -v
```

## Engineering principles

- **Deterministic / LLM boundary is strict.** Counting, scoring, filtering, grouping, and date math are plain Python. The LLM is used only for understanding text and writing prose.
- **Structured output everywhere.** Every LLM classification step uses Pydantic-validated JSON. Invalid output retries once, then routes to `needs_review`.
- **Offline-first.** GitHub responses are cached locally. Run with `--offline` to use the committed snapshot.
- **Cost-aware.** Token usage and cost estimate are logged on every LLM call.

### Rules the numbers follow

An outside code review found four places where a correct-looking number could mislead. Each fix became a rule for the whole repo, with a test that fails if it breaks:

- **Turn counts into rates before comparing periods.** The throughput trend compared a 14-day count with a 7-day average, so a steady team looked twice as fast. Both sides are now PRs merged per week, and tests cover 3- to 28-day windows.
- **Name a metric for what it counts.** "Reviewer Load" only counted open PRs where someone was a requested reviewer. It's now "Pending Review Requests", and the digest says it ignores PR size and reviews nobody requested.
- **Volume never ranks a critical issue away.** Multiplying reach by severity let one critical report score 25 times lower than a cosmetic issue a hundred people reported. A theme with any critical issue now goes on a separate escalation path and is listed first.
- **Tests check the exact expected value.** A test whose comment expected 1.33 only checked "more than 1", so it would also pass at 3 (the real value turned out to be 2.33, and the comment was wrong too). Tests now use `pytest.approx` with the exact figure.

## Project layout

```
common/           Shared GitHub client, LLM client, config
delivery_digest/  Tool 1: weekly metrics + leadership narrative
release_notes/    Tool 2: customer-facing + internal release notes
feedback_triage/  Tool 3: issue classification + prioritized themes
data/             Committed snapshots of real GitHub data
tests/            pytest suite (deterministic logic + e2e offline/dry-run)
.github/          CI workflow + manually triggered digest
```

---

## How I'd roll this out in an R&D org

### Data sources

GitHub Issues and PRs work here because the data is public. In a real org I'd swap in:

- **Delivery metrics:** Jira/Linear for issue tracking, CI/CD webhooks for build and deploy events, feature-flag systems (LaunchDarkly, Statsig) for rollout state. DORA metrics (lead time, deployment frequency, change failure rate, MTTR) are the natural next step once CI/CD data is wired in.
- **Release notes:** same PR data, but from a private GitHub/GitLab org with a service account token.
- **Feedback triage:** Jira or Linear for internal bug reports; Intercom, Zendesk, or Pendo for customer-facing feedback. Combining both surfaces the internal/external gap.

### Delivery

Files committed to a repo are fine for a demo. In production:

- Digest → Slack message in `#eng-leadership` with a "read in Notion" link, or directly in email via SendGrid.
- Release notes → auto-opened draft PR in the docs repo, assigned to the PM for review and merge.
- Triage report → posted to a Confluence page or Notion database on a weekly schedule; CSV imported to Jira as a sprint-planning input.

### Rollout plan

1. **Pilot with one team** (4–6 weeks). Pick a team with a willing lead. Run the tools on their real data, review output together weekly, adjust prompts and thresholds until the output is useful without editing.
2. **Define success metrics before expanding** (proposed targets, not achieved results):
   - Time engineering leads spend on status reporting (target: cut by ≥50%).
   - Triage turnaround: days from issue filed to theme-scored and triaged (target: same week).
   - Release notes edit rate: % of generated notes published without manual rewrites (target: ≥70% within 2 months).
3. **Feedback loop:** monthly 15-minute review with the pilot team. Treat the prompt, the filter rules, and the scoring weights as config — version-controlled, not hardcoded, so non-engineers can tune them.
4. **Expand team by team**, not all at once. Each team has different label conventions and triage habits; onboarding one at a time keeps regressions small.

### Risks and controls

| Risk | Control |
|------|---------|
| Customer ticket content sent to an external LLM | Data classification review before connecting any customer-facing source. PII scrubbing or on-prem/VPC deployment if required by policy. |
| LLM writes incorrect release notes that go public | Human approval gate: output is a draft PR, not a publish. An accuracy check compares the PRs covered with the published release notes. |
| Prompt drift degrades output quality silently | Spot-check a sample of classified issues each sprint. Alert if `needs_review` rate exceeds a threshold (e.g., >15%). |
| Cost overrun | Token usage and estimated cost are logged per call. Set a monthly budget alert in the LLM provider console. Batch classification reduces call volume by ~10–20×. |
| Model is wrong and nobody catches it | The deterministic/LLM boundary limits blast radius: counts and dates come from tested code, not the LLM. LLM errors show up in prose and classifications, which go through human review before action. |

### Ownership

| What | Owner |
|------|-------|
| Tool infrastructure, CI, snapshot refresh | Platform / Eng Ops |
| Prompt text and filter rules | Product Ops lead (non-engineer editable) |
| Scoring thresholds | PM + Eng lead together, reviewed quarterly |
| Human review of `needs_review` items | On-call PM rotation |
