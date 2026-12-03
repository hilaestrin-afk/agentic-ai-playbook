"""
Deterministic post-check: flag numbers in the generated narrative that
don't appear anywhere in the input payload. Catches hallucinated stats.

Numbers <= 10 are ignored — they appear too often as ordinals and small
counts to be useful signal.
"""
from __future__ import annotations

import json
import re
from typing import NamedTuple


class NarrativeCheckResult(NamedTuple):
    passed: bool
    suspicious: list[str]  # number strings in narrative not found in payload


def _numbers(text: str) -> set[str]:
    return set(re.findall(r'\b\d+(?:\.\d+)?\b', text))


def check_narrative(narrative_fields: list[str], payload: dict) -> NarrativeCheckResult:
    """Check that every number > 10 in the narrative appears in the payload."""
    payload_nums = _numbers(json.dumps(payload))
    combined = " ".join(narrative_fields)
    narrative_nums = _numbers(combined)
    suspicious = sorted(
        n for n in narrative_nums - payload_nums if float(n) > 10
    )
    return NarrativeCheckResult(passed=len(suspicious) == 0, suspicious=suspicious)
