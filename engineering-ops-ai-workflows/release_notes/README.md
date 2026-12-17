# Release Notes Generator

**Personal portfolio project.** Not from a past employer.  
**Data source:** [trufflesecurity/trufflehog](https://github.com/trufflesecurity/trufflehog) (public GitHub).

---

## 1. Problem

**Who does this today:** A PM or EM collects merged PRs manually, filters out CI noise, and writes two versions — one for customers, one for the internal CS and Sales team. Done carefully, this takes 1–2 hours per release. Done quickly, it misses changes or uses jargon customers don't understand.

**What this replaces:** Manual PR review, noise filtering, and dual-audience writing.

---

## 2. How it works

```
GitHub API (merged PRs between two tags/dates)
        │
        ▼
[ filter.py ]  ← deterministic
  Drops: CI, refactors, deps, chores, typos
  Logs every dropped PR with reason
        │
        ▼
[ grouper.py ]  ← deterministic
  Assigns preliminary category:
  New / Improved / Fixed / Breaking
  (based on labels + title keywords)
        │
        ▼
[ writer.py ]  ← LLM
  Rewrites each change benefit-first,
  may override preliminary category,
  writes internal_note for CS/Sales
  Every line linked to its source PR
        │
        ├─────────────────────────────────────┐
        ▼                                     ▼
[ accuracy_check.py ]  ← deterministic   release notes output
  Compares PR coverage vs. real             customer .md
  published release body                   internal .md
```

---

## 3. Real sample output

See [`examples/`](examples/) — generated from real trufflehog release data.

---

## 4. Where the LLM can be wrong, and how the tool handles it

| Risk | Mitigation |
|------|-----------|
| Invented change descriptions | Every line includes a `(#PR)` link to the source; customer can verify |
| Wrong category (e.g. bug filed as feature) | The filter and grouper run first deterministically; LLM can refine but can't add items |
| Missing changes | Accuracy check compares PR numbers with the real published release body and reports gaps |
| Vague PR body → vague note | LLM is instructed to write "Details pending — see PR" rather than guess |

---

## 5. How I'd roll this out to a team

**Pilot:** Next 3 releases. PM reviews the generated notes before publishing; tracks edits made.

**Success metric:** PM spends < 15 minutes reviewing and publishing instead of writing from scratch. CS/Sales reports the internal notes are more useful than the previous format.

**Feedback loop:** Every edit the PM makes is a labeled training example. After 10 releases, the most common edits become explicit filter rules or prompt improvements.

**When NOT to add this process:** Teams shipping multiple times per day — release notes at that cadence are changelog automation territory (e.g. conventional commits), not LLM generation.

---

## 6. Time saved (estimate)

| Activity | Before | After | Saved |
|----------|--------|-------|-------|
| Collecting and reading merged PRs | ~45 min | ~0 (automated) | 45 min |
| Filtering noise | ~15 min | ~0 (automated, logged) | 15 min |
| Writing customer notes | ~30 min | ~10 min review | 20 min |
| Writing internal CS notes | ~20 min | ~5 min review | 15 min |
| **Total per release** | **~110 min** | **~15 min** | **~95 min** |

_Assumption: one PM, releases every 1–2 weeks. Setup time ~3 hours one-time._
