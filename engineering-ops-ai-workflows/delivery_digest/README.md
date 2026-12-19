# Weekly Delivery Digest

**Personal portfolio project.** Not from a past employer.  
**Data source:** [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog) (public GitHub).

---

## 1. Problem

**Who does this today:** Engineering managers pull status from standups, Slack threads, and Jira queries. It takes 30–60 minutes every week to assemble enough signal to write a meaningful update for leadership, and the result is inconsistent — different EMs report differently, and leadership can't compare across teams.

**What this replaces:** Manual weekly status collection and narrative writing.

---

## 2. How it works

```
GitHub API (PRs + Issues + Reviews)
        │
        ▼
[ metrics.py ]  ← deterministic
  PRs merged, cycle time, time to first review,
  throughput trend, stale PRs, aging bugs
        │
[ bottlenecks.py ]  ← deterministic
  Awaiting review, long discussions,
  pending review requests per reviewer
        │
        ├──────────────────────────────────┐
        ▼                                  ▼
[ narrative.py ]  ← LLM only        [ charts.py ]  ← no LLM
  Writes leadership prose               HTML charts
  (what moved / at risk /
   needs decision)
        │
        ▼
  digest_YYYY-MM-DD.md
  digest_YYYY-MM-DD.html
```

The LLM receives only pre-computed numbers and a list of PR titles/links. It cannot see raw code or invent metrics.

**Time to first review** runs from when a PR was opened, or marked ready if it started as a draft, to the first review's `submitted_at` in GitHub's PR reviews API. Reviews by bots or the PR's author don't count, nor do reviews left before the PR was ready or after it merged. The digest shows the median and how many merged PRs it covers. Without review data it says "unavailable"; no other date is used instead.

**Throughput trend** compares PRs merged per week in the report window with PRs merged per week over the last 4 weeks. Both sides are rates, so `--days 14` or `--days 28` at a steady pace shows 1.0×, not 2.0× or 4.0×. The digest shows both rates beside the ratio.

**Pending Review Requests** counts, per person, the open PRs where GitHub lists them as a requested reviewer. It's a rough sign of review load, not the load itself: it doesn't weigh PR size or complexity, leaves out reviews nobody requested, and GitHub drops a person from the list once they submit a review. Digests before 19 December called this table "Reviewer Load".

The saved snapshot has real review history for PRs merged in its last 7 days (`python -m common.github_client --fetch-reviews`). The 3 December example was generated before this was added, so it shows "n/a". The 19 December example has review history for all 11 PRs it counts as merged.

---

**Times and time zones:** the 7-day window is the 7 × 24 hours before the run, in UTC, and the digest says so with hours ("Window: 7 days, 2026-12-12 16:05 to 2026-12-19 16:05 UTC"). A date alone would leave a reader in Tel Aviv and one in New York with different weeks. The date in the title and file name is the UTC date of the run. Digests made before this change give only the date, and the recount script then finds the hour by searching that day.

## 3. Real sample output

See [`examples/`](examples/) — generated from real trufflehog GitHub data.

- **19 December (current):** fetched live from GitHub, then rebuilt from the saved data in `data/trufflehog_snapshot_2026-12-19/` so anyone gets the same report. No API key was used, so the summary lines are rule-based (marked `[dry-run]`); every number, table and link comes from the data.
- **3 December (kept as a found-and-fixed example):** made when the tool fetched at most 200 open PRs, while GitHub showed 354 open, so its stale PR, bottleneck and reviewer figures are too low. The tool now fetches them all, and says so in the digest if saved data looks cut off.

To recount a digest's numbers from the saved data, without using the digest's own code:

```bash
python scripts/check_digest.py
```

---

## 4. Where the LLM can be wrong, and how the tool handles it

| Risk | Mitigation |
|------|-----------|
| Hallucinated PR titles or numbers | LLM only receives the actual PR list; Markdown links point to real PRs |
| Wrong assessment of "at risk" | Narrative is LLM opinion, clearly labeled; raw metrics table is always present for verification |
| Stale data | Digest header shows the generation date and data window |

---

## 5. How I'd roll this out to a team

**Pilot:** One engineering team, one sprint. Run it in parallel with the existing manual digest for 2 weeks.

**Success metric:** EM spends < 5 minutes reviewing and editing the digest instead of writing from scratch. Leadership finds the narrative at least as useful as the manual version.

**Feedback loop:** EMs annotate what the narrative got wrong. Those annotations become prompt improvements or additional deterministic guardrails.

**When NOT to add this process:** Teams smaller than 3 engineers, or teams where leadership is already in the daily Slack channels — the overhead of a weekly digest adds no value.

---

## 6. Time saved (estimate)

| Activity | Before | After | Saved |
|----------|--------|-------|-------|
| Pulling metrics from Jira/GitHub | ~20 min/week | ~0 (automated) | 20 min |
| Writing the narrative | ~20 min/week | ~5 min review/edit | 15 min |
| **Total** | **~40 min/week** | **~5 min/week** | **~35 min/week** |

_Assumption: one EM, one team. Does not account for setup time (~2 hours one-time) or occasional prompt tuning. Actual savings vary with team size and reporting cadence._
