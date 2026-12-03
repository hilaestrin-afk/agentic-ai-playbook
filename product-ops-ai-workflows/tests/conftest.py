"""
Shared pytest fixtures.

- offline_issues / offline_prs / offline_releases: load committed snapshot files
- stub_llm: monkeypatches llm_client so tests run without ANTHROPIC_API_KEY
- make_issue / make_pr: factories for deterministic test data
"""
import json
from pathlib import Path

import pytest

from tests.factories import make_issue, make_pr  # re-export for conftest fixtures

SNAPSHOT_DIR = Path(__file__).parent.parent / "data" / "trufflehog_snapshot"


def _load(name: str) -> list[dict]:
    p = SNAPSHOT_DIR / f"{name}.json"
    if not p.exists():
        return []
    return json.loads(p.read_text())


@pytest.fixture
def offline_issues():
    return _load("issues_open")


@pytest.fixture
def offline_prs_closed():
    return _load("prs_closed")


@pytest.fixture
def offline_releases():
    return _load("releases")


@pytest.fixture
def stub_llm(monkeypatch):
    """Replace llm_client calls with deterministic stubs for dry-run tests."""
    import common.llm_client as llm

    def _stub_call(system, messages, **kwargs):
        return "stub narrative text"

    def _stub_structured(system, messages, schema, **kwargs):
        return schema.model_construct()

    monkeypatch.setattr(llm, "call", _stub_call)
    monkeypatch.setattr(llm, "call_structured", _stub_structured)
