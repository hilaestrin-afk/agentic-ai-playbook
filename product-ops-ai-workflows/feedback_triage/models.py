from __future__ import annotations
from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field


class IssueType(str, Enum):
    bug = "bug"
    feature_request = "feature_request"
    question = "question"
    docs = "docs"


class Severity(str, Enum):
    critical = "critical"   # blocks users from using the tool
    high = "high"           # significant pain, workaround exists
    medium = "medium"       # notable but not blocking
    low = "low"             # nice-to-have


class IssueClassification(BaseModel):
    issue_number: int
    issue_type: IssueType
    product_area: str = Field(description="Short label, e.g. 'detectors', 'CI integration', 'false positives'.")
    severity: Severity
    one_line_summary: str = Field(description="One sentence: what the user wants or what broke.")
    confidence: float = Field(ge=0.0, le=1.0, description="Model's confidence in this classification (0–1).")
    needs_review: bool = Field(default=False, description="True if confidence < 0.7 or the issue is ambiguous.")


class Theme(BaseModel):
    theme_id: str
    label: str = Field(description="Short name for this cluster of issues.")
    issue_numbers: list[int]
    unique_users: int
    representative_summary: str
    score: float = Field(description="Priority score (frequency × severity × recency).")
    rationale: str = Field(default="", description="LLM-written rationale for this theme's priority.")
