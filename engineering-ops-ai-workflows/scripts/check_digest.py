"""
Recount the numbers in a delivery digest from the saved GitHub data.

    python scripts/check_digest.py                 # every example, each against the snapshot of its date
    python scripts/check_digest.py path/to/digest.md --data path/to/snapshot

This deliberately imports nothing from delivery_digest: sharing its code would
repeat its mistakes. It needs no API key, network access or packages.

Digests record a date but not a time, and some numbers change during the day.
The script looks for one moment on the report date when every number matches.

It checks the arithmetic, not whether the definitions (such as "stale" meaning
7 days) are good ones. Numbers in the AI-written summary with no match are
listed to read by hand. Exit code: 0 if all tables match, 1 if not.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent.parent
DAY = timedelta(days=1)
BUG_LABELS = {"bug", "type: bug", "kind/bug"}


def when(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text.replace("Z", "+00:00")) if text else None


# --- Read the digest -------------------------------------------------------

def table_rows(text: str, heading: str) -> list[list[str]]:
    section = re.search(rf"^## {heading}\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    lines = [l for l in section[1].splitlines() if l.startswith("|")] if section else []
    return [[cell.strip() for cell in l.strip().strip("|").split(" | ")] for l in lines[2:]]


def read_digest(text: str) -> dict:
    date = re.search(r"^# Weekly Delivery Digest — (\d{4}-\d\d-\d\d)", text, re.M)
    days = re.search(r"\*\*Window:\*\* (?:last )?(\d+) days", text)
    # Newer digests give the window's exact end, e.g. "to 2026-12-19 16:05 UTC"
    end = re.search(r"\*\*Window:\*\* \d+ days, .* to (\d{4}-\d\d-\d\d \d\d:\d\d) UTC", text)
    metrics = dict(table_rows(text, "Metrics"))
    if not (date and days and metrics):
        raise ValueError("not a delivery digest: date, window or metrics table missing")
    # Older digests say "This Week" whatever the window; newer ones name the window
    merged = re.search(
        r"^## PRs Merged (?:This Week|in the Last \d+ Days)\n(.*?)(?=^## |\Z)", text, re.M | re.S
    )
    summary = re.search(r"^## Summary\n(.*?)(?=^## )", text, re.M | re.S)
    return {
        "date": datetime.fromisoformat(date[1]).replace(tzinfo=timezone.utc),
        "days": int(days[1]),
        "end": datetime.fromisoformat(end[1]).replace(tzinfo=timezone.utc) if end else None,
        "metrics": metrics,
        "merged": re.findall(r"\(#(\d+)\)$", merged[1], re.M) if merged else [],
        # Titles may contain " | ", so take the last two cells, not fixed positions
        "bottlenecks": {
            re.search(r"#(\d+)", row[0])[1]: (int(row[-2]), row[-1])
            for row in table_rows(text, "Bottlenecks")
        },
        # "Reviewer Load" in older digests; same count, renamed to say what it measures
        "reviewers": {
            row[0].lstrip("@"): (int(row[1]), re.findall(r"\d+", row[2]))
            for row in table_rows(text, "Pending Review Requests") or table_rows(text, "Reviewer Load")
        },
        "summary": summary[1] if summary else "",
    }


# --- Recount from the saved data -------------------------------------------

def load(data: Path) -> dict:
    def read(name: str, default=None):
        path = data / f"{name}.json"
        if default is not None and not path.exists():
            return default
        return json.loads(path.read_text())

    source = {
        "closed": read("prs_closed"),
        "open": read("prs_open"),
        "issues": read("issues_open"),
        "reviews": read("pr_reviews", {}),
    }
    for item in source["closed"] + source["open"] + source["issues"]:
        item["created"], item["updated"] = when(item["created_at"]), when(item["updated_at"])
        item["merged"] = when(item.get("merged_at"))
    source["latest"] = max(
        i["updated"] for i in source["closed"] + source["open"] + source["issues"]
    )
    return source


def first_review_hours(pr: dict, history: dict) -> float | None:
    start = pr["created"]
    changes = sorted((when(e["created_at"]), e["event"]) for e in history["draft_events"])
    if changes and changes[0][1] == "ready_for_review":
        start = changes[0][0]
    for submitted, user in sorted(
        ((when(r["submitted_at"]), r["user"]) for r in history["reviews"] if r["submitted_at"]),
        key=lambda pair: pair[0],
    ):
        by_author = user["login"] is not None and user["login"] == pr["user"]["login"]
        if start <= submitted <= pr["merged"] and user["type"] != "Bot" and not by_author:
            return (submitted - start).total_seconds() / 3600
    return None


def recount(source: dict, now: datetime, days: int) -> dict:
    merged = [p for p in source["closed"] if p["merged"] and p["merged"] >= now - days * DAY]
    last_28 = [p for p in source["closed"] if p["merged"] and p["merged"] >= now - 28 * DAY]
    cycle = [(p["merged"] - p["created"]).total_seconds() / 3600 for p in merged]
    waits = [
        first_review_hours(p, source["reviews"][str(p["number"])])
        for p in merged if str(p["number"]) in source["reviews"]
    ]
    waits = [w for w in waits if w is not None]

    blocked = {}
    reviewers = defaultdict(list)
    for pr in source["open"]:
        idle = (now - pr["updated"]).days
        reason = None
        if pr["requested_reviewers"] and idle >= 2:
            reason = "awaiting_review"
        elif pr.get("comments", 0) >= 15:
            reason = "long_discussion"
        elif idle >= 7:
            reason = "stale"
        if reason:
            blocked[str(pr["number"])] = ((now - pr["created"]).days, reason)
        for reviewer in pr["requested_reviewers"]:
            reviewers[reviewer["login"]].append(str(pr["number"]))

    # Per-week rates on both sides, so a 14-day window isn't read as 2x
    per_week = len(merged) / days * 7
    baseline = len(last_28) / 4
    trend = per_week / baseline if baseline else 1.0
    trend_text = (
        f"{trend:.2f}× ({per_week:.1f} PRs merged per week in this window "
        f"vs. {baseline:.1f} per week over the last 4 weeks)"
    )
    return {
        "metrics": {
            "PRs merged": str(len(merged)),
            "Median cycle time": f"{median(cycle):.1f} h" if cycle else "n/a",
            "Median time to first review": f"{median(waits):.1f} h" if waits else None,
            "Stale open PRs": str(sum(p["updated"] < now - 7 * DAY for p in source["open"])),
            "Aging open bugs": str(sum(
                i["created"] < now - 14 * DAY
                and any(l["name"].lower() in BUG_LABELS for l in i["labels"])
                for i in source["issues"]
            )),
            "Throughput trend": trend_text,
        },
        "cycle_hours": median(cycle) if cycle else None,
        "idle_days": {str(p["number"]): (now - p["updated"]).days for p in source["open"]},
        "first_review_coverage": f"{len(waits)} of {len(merged)}",
        "merged": [str(p["number"]) for p in merged],
        "weekly_average": baseline,
        "per_week": per_week,
        "old_trend_text": f"{trend:.2f}× vs. 4-week avg",
        "trend": trend,
        "bottlenecks": blocked,
        "reviewers": dict(reviewers),
    }


# --- Compare ---------------------------------------------------------------

def compare(digest: dict, actual: dict) -> list[tuple[str, str, str, bool | None]]:
    """Rows of (what, in digest, recounted, matches); None means nothing to check."""
    rows = []
    for label, shown in digest["metrics"].items():
        name = re.sub(r" \(.*", "", label)
        expected = actual["metrics"].get(name)
        if name == "Median time to first review":
            if shown.startswith(("n/a", "unavailable")):
                rows.append((name, shown, "no figure given", None))
                continue
            coverage = re.search(r"\((\d+ of \d+)", label)
            shown = f"{shown} ({coverage[1] if coverage else '?'})"
            expected = f"{expected} ({actual['first_review_coverage']})"
        if name == "Throughput trend" and shown.endswith("vs. 4-week avg"):
            expected = actual["old_trend_text"]  # older digests show only the ratio
        # "at least 167" is how the digest marks a count from a cut-off list
        rows.append((name, shown, str(expected), shown.removeprefix("at least ") == expected))

    # The digest lists at most 30 merged PRs, 15 bottlenecks, 10 reviewers
    listed, merged = digest["merged"], actual["merged"]
    rows.append((
        "Merged PR list", f"{len(listed)} PRs", f"{len(merged)} PRs",
        set(listed) <= set(merged) and len(set(listed)) == min(len(merged), 30),
    ))

    shown, blocked = digest["bottlenecks"], actual["bottlenecks"]
    good = sum(blocked.get(n) == value for n, value in shown.items())
    left_out = [age for n, (age, _) in blocked.items() if n not in shown]
    oldest_shown = not left_out or min((a for a, _ in shown.values()), default=0) >= max(left_out)
    rows.append((
        "Bottlenecks (age, reason)", f"{len(shown)} rows", f"{good} correct",
        good == len(shown) == min(len(blocked), 15) and oldest_shown,
    ))

    shown, requests = digest["reviewers"], actual["reviewers"]
    good = sum(
        n in requests and count == len(requests[n]) and prs == requests[n][:5]
        for n, (count, prs) in shown.items()
    )
    skipped = [len(prs) for n, prs in requests.items() if n not in shown]
    busiest = not skipped or min((c for c, _ in shown.values()), default=0) >= max(skipped)
    rows.append((
        "Pending review requests", f"{len(shown)} rows", f"{good} correct",
        good == len(shown) == min(len(requests), 10) and busiest,
    ))
    return rows


def best_moment(digest: dict, source: dict):
    """
    The moment the digest was made. Newer digests say it; for older ones that
    give only the date, the earliest moment on that date with the fewest mismatches.
    """
    if digest.get("end"):
        actual = recount(source, digest["end"], digest["days"])
        return digest["end"], actual, compare(digest, actual)
    start = max(digest["date"], min(source["latest"], digest["date"] + DAY))
    best = None
    moment = start
    while moment < digest["date"] + DAY or best is None:
        actual = recount(source, moment, digest["days"])
        rows = compare(digest, actual)
        wrong = sum(row[3] is False for row in rows)
        if best is None or wrong < best[0]:
            best = (wrong, moment, actual, rows)
        if wrong == 0:
            break
        moment += timedelta(minutes=5)
    return best[1:]


def unmatched_summary_numbers(digest: dict, actual: dict, source: dict) -> list[str]:
    """Numbers in the AI-written summary that no recounted figure explains."""
    known = {float(digest["days"]), 28.0, 4.0}
    for value in actual["metrics"].values():
        known.update(float(n) for n in re.findall(r"^\d+(?:\.\d+)?", value or ""))
    known.add(round(actual["weekly_average"], 1))
    known.add(round(actual["per_week"], 1))
    known.add(float(abs(round((round(actual["trend"], 2) - 1) * 100))))
    known.add(round(actual["cycle_hours"] or 0, 2))
    for number in digest["bottlenecks"]:  # only those listed, or almost any number would match
        known.add(float(actual["bottlenecks"].get(number, (0, ""))[0]))
        known.add(float(actual["idle_days"].get(number, 0)))
    known.update(float(len(prs)) for prs in actual["reviewers"].values())
    pr_numbers = {str(p["number"]) for p in source["open"] + source["closed"]}
    assigned = {n for prs in actual["reviewers"].values() for n in prs}

    text = re.sub(r"https?://\S+/pull/(\d+)", r"#\1", digest["summary"])
    text = re.sub(r"\bv\d+(?:\.\d+)+", "", text)  # versions such as v1.2.9
    found = []
    for match in re.finditer(r"(?<![\w.])(#?)(\d+(?:,\d{3})*(?:\.\d+)?)(?!\w)", text):
        number = match[2].replace(",", "")
        ok = number in pr_numbers if match[1] else float(number) in known or number in assigned
        if not ok:
            context = text[max(0, match.start() - 45):match.end() + 30]
            found.append(f"{match[0]}: …{' '.join(context.split())}…")
    return found


def source_warnings(digest: dict, source: dict, moment: datetime) -> list[str]:
    """Reasons the saved data itself may not tell the whole story."""
    warnings = []
    if source["latest"] < digest["date"]:
        warnings.append(
            f"The data ends {source['latest']:%Y-%m-%d %H:%M} UTC, before the report date. "
            "Merges and activity after that are missing."
        )
    # The fetch step keeps a round number of the most recently updated items
    if len(source["open"]) % 100 == 0 and source["open"]:
        warnings.append(
            f"Exactly {len(source['open'])} open PRs are saved, so the list was probably cut off. "
            "The least recently updated PRs go first, so the stale count is a minimum."
        )
    history = moment - max(digest["days"], 28) * DAY
    if len(source["closed"]) % 100 == 0 and min(p["updated"] for p in source["closed"]) > history:
        warnings.append("The closed PR list stops inside the 4-week window, so the trend is off.")
    return warnings


def check(path: Path, source: dict) -> bool:
    digest = read_digest(path.read_text())
    moment, actual, rows = best_moment(digest, source)

    print(f"\n{path.name}: compared with the data as of {moment:%Y-%m-%d %H:%M} UTC\n")
    for name, shown, expected, ok in rows:
        status = {True: "OK", False: "MISMATCH", None: "not checked"}[ok]
        print(f"  {status:<12}{name:<29}{shown:<24}{expected}")
    print("  (columns: result, what, in the digest, recounted)")

    for warning in source_warnings(digest, source, moment):
        print(f"\n  WARNING: {warning}")
    unmatched = unmatched_summary_numbers(digest, actual, source)
    if unmatched:
        print("\n  Read by hand: numbers in the summary that match no recounted figure")
        for item in unmatched:
            print(f"    {item}")

    checked = [row[3] for row in rows if row[3] is not None]
    print(f"\n  {sum(checked)} of {len(checked)} checks match")
    return all(checked)


def main() -> int:
    parser = argparse.ArgumentParser(description="Recount a digest's numbers from saved data.")
    parser.add_argument("digests", nargs="*", type=Path)
    parser.add_argument(
        "--data",
        type=Path,
        help="saved data to recount from (default: data/trufflehog_snapshot_<digest date> "
        "if it exists, else data/trufflehog_snapshot)",
    )
    args = parser.parse_args()

    paths = args.digests or sorted((ROOT / "delivery_digest" / "examples").glob("digest_*.md"))
    if not paths:
        parser.error("no digests found")
    return 0 if all([check(path, load(args.data or data_for(path))) for path in paths]) else 1


def data_for(digest_path: Path) -> Path:
    """The snapshot saved for this digest's date, or the default one."""
    dated = ROOT / "data" / f"trufflehog_snapshot_{digest_path.stem.removeprefix('digest_')}"
    return dated if dated.is_dir() else ROOT / "data" / "trufflehog_snapshot"


if __name__ == "__main__":
    sys.exit(main())
