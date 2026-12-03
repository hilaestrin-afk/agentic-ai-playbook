from __future__ import annotations
from enum import Enum
from pydantic import BaseModel, Field


class ChangeCategory(str, Enum):
    new = "New"
    improved = "Improved"
    fixed = "Fixed"
    breaking = "Breaking"


class ChangeItem(BaseModel):
    category: ChangeCategory
    summary: str = Field(description="One-sentence benefit-first description.")
    pr_number: int
    pr_url: str
    internal_note: str = Field(default="", description="What CS/Sales should tell customers; known limitations.")


class ReleaseNotes(BaseModel):
    version_range: str
    customer_intro: str = Field(description="1-2 sentence intro for the customer-facing notes.")
    changes: list[ChangeItem]
    internal_summary: str = Field(description="2-3 sentence summary for CS and Sales.")
    known_limitations: str = Field(default="", description="Known issues or caveats for this release.")
