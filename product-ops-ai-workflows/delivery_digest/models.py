from __future__ import annotations
from pydantic import BaseModel, Field


class DigestNarrative(BaseModel):
    what_moved: str = Field(description="1-3 sentences on the week's main progress, with PR links.")
    at_risk: str = Field(description="1-3 sentences on items at risk of slipping or blocking others.")
    needs_decision: str = Field(description="1-3 sentences on items that need a leadership decision or unblock.")
    one_line_summary: str = Field(description="Single sentence suitable for a Slack status or email subject.")
    needs_review: bool = Field(
        default=False,
        description="Set to True if the narrative failed the number-consistency check after retry.",
    )
