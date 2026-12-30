"""Pydantic models for API request validation and responses."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class CampaignCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    product_name: str = Field(..., min_length=1, max_length=120)
    product_summary: str = Field(..., min_length=10, max_length=1000)
    product_url: str = Field(default="", max_length=300)
    subreddits: list[str] = Field(..., min_length=1)
    keywords: list[str] = Field(..., min_length=1)
    daily_limit: int = Field(default=10, ge=1, le=50)


class DiscoveryRequest(BaseModel):
    limit_per_subreddit: int = Field(default=10, ge=1, le=50)
    min_relevance: float | None = Field(default=None, ge=0.0, le=1.0)


class DraftReviewRequest(BaseModel):
    action: Literal["approve", "reject"]
    edited_reply: str | None = Field(default=None, min_length=10, max_length=4000)
    reviewer_note: str = Field(default="", max_length=500)


class LeadCreate(BaseModel):
    discussion_id: int
    handle: str = Field(..., min_length=1, max_length=80)
    interest_level: Literal["low", "medium", "high"] = "medium"
    notes: str = Field(default="", max_length=1000)
