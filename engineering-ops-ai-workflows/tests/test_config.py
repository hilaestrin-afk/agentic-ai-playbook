"""Cost estimates use the published per-million-token prices."""
import pytest

from common.config import cost_estimate


@pytest.mark.parametrize("model, expected", [
    # https://platform.claude.com/docs/en/about-claude/pricing, checked 2026-12-19
    ("claude-sonnet-4-6", 3.00 + 15.00),
    ("claude-opus-4-7", 5.00 + 25.00),
    ("claude-haiku-4-5-20251001", 1.00 + 5.00),
])
def test_cost_of_a_million_tokens_each_way(model, expected):
    assert cost_estimate(model, 1_000_000, 1_000_000) == pytest.approx(expected)
