"""
Thin wrapper around the Anthropic SDK.

Responsibilities:
- Inject API key and model from config
- Log token usage and cost after every call
- Retry once on JSON/Pydantic parse failure, then surface the error to callers
  so they can route to needs_review
"""
import json
import logging
from typing import Any, TypeVar

import anthropic
from pydantic import BaseModel, ValidationError

from .config import ANTHROPIC_API_KEY, MODEL, cost_estimate

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

_client: anthropic.Anthropic | None = None


def _get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
    return _client


def call(
    system: str,
    messages: list[dict],
    max_tokens: int = 2048,
) -> str:
    """Plain text LLM call. Returns the assistant's text."""
    resp = _get_client().messages.create(
        model=MODEL,
        system=system,
        messages=messages,
        max_tokens=max_tokens,
    )
    _log_usage(resp)
    return resp.content[0].text


def call_structured(
    system: str,
    messages: list[dict],
    schema: type[T],
    max_tokens: int = 2048,
) -> T:
    """
    LLM call that returns a validated Pydantic model.
    Retries once on parse failure. Raises ValueError on second failure
    so callers can route to needs_review.
    """
    schema_json = json.dumps(schema.model_json_schema(), indent=2)
    full_system = (
        f"{system}\n\n"
        f"Respond with a single JSON object matching this schema (no markdown, no explanation):\n"
        f"```json\n{schema_json}\n```"
    )

    for attempt in range(2):
        resp = _get_client().messages.create(
            model=MODEL,
            system=full_system,
            messages=messages,
            max_tokens=max_tokens,
        )
        _log_usage(resp)
        raw = resp.content[0].text.strip()
        # Strip optional markdown code fences
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        try:
            return schema.model_validate_json(raw)
        except (ValidationError, json.JSONDecodeError) as exc:
            if attempt == 0:
                log.warning("Structured output parse failed (attempt 1), retrying: %s", exc)
            else:
                raise ValueError(f"Structured output failed after 2 attempts: {exc}") from exc

    raise RuntimeError("unreachable")


def _log_usage(resp: Any) -> None:
    usage = getattr(resp, "usage", None)
    if not usage:
        return
    inp = getattr(usage, "input_tokens", 0)
    out = getattr(usage, "output_tokens", 0)
    cost = cost_estimate(MODEL, inp, out)
    log.info("tokens: %d in / %d out | est. cost $%.4f | model: %s", inp, out, cost, MODEL)
