"""Audience discovery and relevance/intent scoring service."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.connectors.reddit_client import RedditPost

PROBLEM_PATTERNS = (
    "how are you",
    "looking for",
    "struggling to",
    "best way",
    "recommend",
    "alternative to",
    "tired of",
    "spends",
    "manual",
    "reliable",
)

STOP_WORDS = {"the", "and", "for", "with", "that", "this", "from", "into", "your", "are"}


@dataclass(frozen=True)
class ScoredDiscussion:
    post: RedditPost
    relevance_score: float
    intent_label: str
    matched_keywords: list[str]


def _tokenize(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return {tok for tok in tokens if len(tok) > 2 and tok not in STOP_WORDS}


def score_post(post: RedditPost, keywords: list[str], product_summary: str) -> ScoredDiscussion:
    combined = f"{post.title} {post.body}".lower()
    post_tokens = _tokenize(combined)
    summary_tokens = _tokenize(product_summary)

    matched_keywords: list[str] = []
    for kw in keywords:
        cleaned = kw.strip().lower()
        if not cleaned:
            continue
        if cleaned in combined:
            matched_keywords.append(cleaned)

    kw_ratio = (len(matched_keywords) / len(keywords)) if keywords else 0.0
    summary_overlap = (
        len(post_tokens & summary_tokens) / max(len(summary_tokens), 1)
        if summary_tokens
        else 0.0
    )
    problem_hits = sum(1 for phrase in PROBLEM_PATTERNS if phrase in combined)
    intent_boost = min(problem_hits * 0.12, 0.30)
    engagement_boost = min((post.score + post.num_comments) / 400.0, 0.10)

    raw_score = (0.50 * kw_ratio) + (0.25 * min(summary_overlap * 3.0, 1.0)) + intent_boost + engagement_boost
    relevance_score = round(min(max(raw_score, 0.0), 1.0), 3)

    if problem_hits >= 2:
        intent_label = "high_intent_problem"
    elif problem_hits == 1:
        intent_label = "solution_seeking"
    elif matched_keywords:
        intent_label = "topical_discussion"
    else:
        intent_label = "low_signal"

    return ScoredDiscussion(
        post=post,
        relevance_score=relevance_score,
        intent_label=intent_label,
        matched_keywords=matched_keywords,
    )
