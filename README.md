# aEngineering Ops AI Workflows

I'm a Product Operations / Technical PM lead building AI-assisted tools for engineering workflows.

This repo contains working examples of internal tooling I'd build to reduce manual status work in an R&D org. The tools use Claude to handle the text-understanding and prose-writing steps while keeping all counting, scoring, and filtering in plain deterministic Python.

## What's here

### [product-ops-ai-workflows/](product-ops-ai-workflows/)

Three independent tools that run on real public data from [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog):

| Tool | What it does |
|------|-------------|
| **Weekly Delivery Digest** | Computes PR cycle time, stale counts, and reviewer load; writes a leadership narrative with links |
| **Release Notes Generator** | Filters noise PRs, groups by category, writes customer-facing and internal CS/Sales versions |
| **Feedback Triage** | Classifies open issues, clusters into themes, scores by frequency × severity × recency |

## Why workflows, not agents

These are **AI-assisted workflows** — deterministic pipelines with LLM steps for text understanding and prose writing — not autonomous agents. This is a deliberate design choice. Deterministic code handles counting, dates, filtering, and scoring because those steps are testable, auditable, and cheap to debug. The LLM handles only the parts that require language understanding: classifying freeform text and writing readable output. That boundary makes the tools easier to trust, cheaper to run, and straightforward to hand off to a team.

## Example outputs

- [Weekly Delivery Digest](product-ops-ai-workflows/delivery_digest/examples/digest_2026-12-03.md)
- [Release Notes (customer)](product-ops-ai-workflows/release_notes/examples/release_notes_customer_3-99-9_3-100-1.md)
- [Release Notes (internal)](product-ops-ai-workflows/release_notes/examples/release_notes_internal_3-99-9_3-100-1.md)
- [Feedback Triage Report](product-ops-ai-workflows/feedback_triage/examples/triage_report.md)

## Try the dry-run demo

No API key or network access needed. This runs all three tools on the committed data snapshot:

```bash
cd product-ops-ai-workflows
pip install -e ".[dev]"
make demo
```

Reports are written to `product-ops-ai-workflows/demo_output/`. The data, metrics and scoring are real; simple rules stand in for the text Claude would write. The example outputs above show the real thing.

## References that would need updating if the repo is renamed

- `common/config.py` → `PORTFOLIO_REPO_URL` default value
- `product-ops-ai-workflows/README.md` → CI badge URL
- Both `.github/workflows/*.yml` → badge and any hardcoded repo references
