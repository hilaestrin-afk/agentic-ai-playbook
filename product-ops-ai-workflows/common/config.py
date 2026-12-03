import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

ANTHROPIC_API_KEY: str = os.environ.get("ANTHROPIC_API_KEY", "")
GITHUB_TOKEN: str = os.environ.get("GITHUB_TOKEN", "")
MODEL: str = os.environ.get("MODEL", "claude-sonnet-4-6")
GITHUB_REPO: str = os.environ.get("GITHUB_REPO", "trufflesecurity/trufflehog")
PORTFOLIO_REPO_URL: str = os.environ.get(
    "PORTFOLIO_REPO_URL", "https://github.com/hilaestrin-afk/agentic-ai-playbook"
)

ROOT = Path(__file__).parent.parent
SNAPSHOT_DIR = ROOT / "data" / "trufflehog_snapshot"
SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)

# Pricing per million tokens (input / output) — update if model changes
_PRICING: dict[str, tuple[float, float]] = {
    "claude-sonnet-4-6": (3.00, 15.00),
    "claude-opus-4-7": (15.00, 75.00),
    "claude-haiku-4-5-20251001": (0.80, 4.00),
}

def cost_estimate(model: str, input_tokens: int, output_tokens: int) -> float:
    prices = _PRICING.get(model, (3.00, 15.00))
    return (input_tokens / 1_000_000) * prices[0] + (output_tokens / 1_000_000) * prices[1]
