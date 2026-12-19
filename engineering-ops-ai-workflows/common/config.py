import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

ANTHROPIC_API_KEY: str = os.environ.get("ANTHROPIC_API_KEY", "")
GITHUB_TOKEN: str = os.environ.get("GITHUB_TOKEN", "")
MODEL: str = os.environ.get("MODEL", "claude-sonnet-4-6")
GITHUB_REPO: str = os.environ.get("GITHUB_REPO", "trufflesecurity/trufflehog")
PORTFOLIO_REPO_URL: str = os.environ.get(
    "PORTFOLIO_REPO_URL", "https://github.com/hilaestrin-afk/engineering-ops-ai-workflows"
)

ROOT = Path(__file__).parent.parent
# Where fetched data is saved and offline runs read from. Set SNAPSHOT_DIR to keep a
# second snapshot (a relative path is read from the project folder).
SNAPSHOT_DIR = ROOT / os.environ.get("SNAPSHOT_DIR", "data/trufflehog_snapshot")
SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)

# --dry-run writes here (git-ignored) so a demo never overwrites the real examples
DEMO_DIR = ROOT / "demo_output"
DEMO_BANNER = (
    "> **Demo mode (`--dry-run`):** no AI was called. Simple rules stand in for the "
    "AI-written text and classifications; the source data is real.\n"
)

# Pricing per million tokens (input / output), from
# https://platform.claude.com/docs/en/about-claude/pricing (checked 2026-12-19)
_PRICING: dict[str, tuple[float, float]] = {
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-opus-4-7": (5.00, 25.00),
    "claude-haiku-4-5-20251001": (1.00, 5.00),
}

def cost_estimate(model: str, input_tokens: int, output_tokens: int) -> float:
    prices = _PRICING.get(model, (3.00, 15.00))
    return (input_tokens / 1_000_000) * prices[0] + (output_tokens / 1_000_000) * prices[1]
