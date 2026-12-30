"""Configuration settings loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_path: str = os.getenv("DATABASE_PATH", "data/reddit_automation.db")
    reddit_client_id: str = os.getenv("REDDIT_CLIENT_ID", "")
    reddit_client_secret: str = os.getenv("REDDIT_CLIENT_SECRET", "")
    reddit_user_agent: str = os.getenv("REDDIT_USER_AGENT", "campaign-assistant/1.0")
    reddit_mode: str = os.getenv("REDDIT_MODE", "mock")  # "mock" or "live"
    llm_api_url: str = os.getenv("LLM_API_URL", "")
    llm_api_key: str = os.getenv("LLM_API_KEY", "")
    llm_model: str = os.getenv("LLM_MODEL", "")
    max_posts_per_day: int = int(os.getenv("MAX_POSTS_PER_DAY", "10"))
    min_relevance_score: float = float(os.getenv("MIN_RELEVANCE_SCORE", "0.45"))


def get_settings() -> Settings:
    return Settings()
