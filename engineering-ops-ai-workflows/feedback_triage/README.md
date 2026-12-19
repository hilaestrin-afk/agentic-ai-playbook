# Feedback Triage

**Personal portfolio project.** Not from a past employer.  
**Data source:** [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog) (public GitHub).

---

## 1. Problem

**Who does this today:** A PM manually reads through GitHub issues, support tickets, and Slack feedback every sprint to decide what's worth prioritizing. With 50–200 open issues, this takes 2–4 hours and produces inconsistent results — priority shifts based on whoever spoke loudest most recently, not actual frequency or severity.

**What this replaces:** Manual issue reading, labelling, deduplication, and prioritization.

---

## 2. How it works

```
GitHub API (open issues + comments)
        │
        ▼
[ classifier.py ]  ← LLM (structured output)
  For each issue:
  - type: bug / feature / question / docs
  - product_area, severity, one-line summary
  - confidence score
  - low confidence → needs_review flag
        │
        ▼
[ clusterer.py ]  ← deterministic
  Groups by (type, product_area); areas differing only
  in capitals or spacing are one theme
  Counts unique users per theme
        │
        ▼
[ scorer.py ]  ← deterministic
  score = frequency × severity × recency
  (all three factors computed in code)
  any critical issue → escalation path, listed first
        │
        ▼
[ reporter.py ]  ← LLM summaries + rationales
  Adds 1-2 sentence summaries and rationale per theme
  A failed summary doesn't stop the rationale
  Partial failures are marked in the report and CSV,
  one short line per distinct error
        │
        ▼
  triage_report.md  (prioritized themes + review queue)
  triage_report.csv (Jira/Linear importable)
```

The LLM scores nothing. Priority is computed entirely in `scorer.py` from three inputs the LLM provides: issue type, product area, and severity.

**Escalation path.** Because the score multiplies reach by severity, one critical report from one user scores 0.01 while a cosmetic issue from 100 users scores 0.25. So any theme with an issue classified as critical is escalated: it is listed before all other themes, whatever its score, and marked in the report and CSV with the critical issues it contains. The score is left as the formula gives it and still orders themes within each group.

---

## 3. Real sample output

See [`examples/`](examples/) — generated from real trufflehog open issues.

---

## 4. Where the LLM can be wrong, and how the tool handles it

| Risk | Mitigation |
|------|-----------|
| Misclassified issue type | Confidence < 0.7 → `needs_review` flag; human reviews those |
| Wrong severity | Severity is one input to the score; frequency and recency balance it. A wrong "critical" puts the theme at the top, where a person checks it first, which is the safer mistake |
| Ambiguous issue → wrong cluster | Needs-review items are excluded from clustering, surfaced separately |
| Hallucinated issue content | LLM receives only the actual issue title + first 600 chars of body |
| Missing theme summary or rationale | Successful themes remain; missing output is marked with a per-theme warning in the report and CSV |
| More themes than the LLM step covers | The top 20 get an LLM summary and rationale; the rest keep one issue's summary, and the report says so |

Items flagged `needs_review` are listed at the bottom of the report with a "low confidence" or "ambiguous" label. The review queue is never hidden.

---

## 5. How I'd roll this out to a team

**Pilot:** One sprint, one PM. Run triage before the sprint planning meeting. PM uses the report as a starting point, not a final answer, and notes which themes they'd rank differently.

**Success metric:** PM can prepare for sprint planning in 20 minutes instead of 2 hours. The top 3 prioritized themes match the PM's own read at least 70% of the time.

**Feedback loop:** Where PM disagrees with the ranking, record the reason. Use those cases to tune severity weights or the clusterer's grouping logic.

**When NOT to add this process:** Teams with fewer than 20 open issues — manual reading is faster and more accurate. Also inappropriate when issues represent active customer escalations with legal or SLA implications.

---

## 6. Time saved (estimate)

| Activity | Before | After | Saved |
|----------|--------|-------|-------|
| Reading and labelling issues | ~90 min/sprint | ~0 (automated) | 90 min |
| Identifying duplicate themes | ~30 min | ~0 (automated) | 30 min |
| Writing priority rationale | ~30 min | ~10 min review | 20 min |
| **Total per sprint** | **~2.5 hours** | **~10 min** | **~2h 20min** |

_Assumption: 50–150 open issues, one PM, bi-weekly sprints. Setup ~3 hours one-time._
