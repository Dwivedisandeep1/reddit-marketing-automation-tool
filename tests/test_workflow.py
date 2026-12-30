"""End-to-end tests for discovery, scoring, review gating, rate limiting, and analytics."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.connectors.reddit_client import RedditPost
from app.db import Database
from app.schemas import CampaignCreate, DraftReviewRequest, LeadCreate
from app.services.campaign_service import CampaignService, RateLimitError
from app.services.discovery import score_post


def _build_service(daily_limit: int = 1) -> tuple[CampaignService, dict]:
    db = Database(":memory:")
    settings = Settings(database_path=":memory:", reddit_mode="mock", min_relevance_score=0.35)
    svc = CampaignService(db=db, settings=settings)
    campaign = svc.create_campaign(
        CampaignCreate(
            name="Onboarding Automation Launch",
            product_name="FlowPilot",
            product_summary="Automated onboarding reports, dashboard summaries, and workflow alerts.",
            product_url="https://example.com/flowpilot",
            subreddits=["saas", "analytics"],
            keywords=["automating", "workflow", "dashboard", "reports", "sql"],
            daily_limit=daily_limit,
        )
    )
    return svc, campaign


def test_relevance_scoring_separates_signal_from_noise() -> None:
    relevant = RedditPost(
        external_id="t3_rel",
        subreddit="saas",
        title="Looking for a workflow automation tool for onboarding reports",
        body="Tired of manual checklists and dashboard reporting every week.",
        author="user_a",
        url="https://reddit.com/r/saas/rel",
        score=40,
        num_comments=15,
    )
    off_topic = RedditPost(
        external_id="t3_noise",
        subreddit="saas",
        title="Best coffee beans for home espresso?",
        body="Sharing my favorite roast from this weekend.",
        author="user_b",
        url="https://reddit.com/r/saas/noise",
        score=10,
        num_comments=2,
    )
    s_rel = score_post(relevant, ["workflow", "automation", "reports"], "Workflow automation for reports")
    s_noise = score_post(off_topic, ["workflow", "automation", "reports"], "Workflow automation for reports")
    assert s_rel.relevance_score > 0.65
    assert s_rel.intent_label == "high_intent_problem"
    assert s_noise.relevance_score < 0.25


def test_discovery_approval_gate_and_rate_limit() -> None:
    svc, campaign = _build_service(daily_limit=1)
    result = svc.run_discovery(campaign["id"], limit_per_subreddit=10)
    assert result["discussions_discovered"] >= 2
    assert result["drafts_created"] >= 2

    drafts = svc.list_drafts(campaign_id=campaign["id"], status="pending_review")
    first, second = drafts[0], drafts[1]
    assert "disclosure" in first["reply_text"].lower()

    # Unapproved drafts cannot be published.
    with pytest.raises(ValueError, match="Only approved drafts"):
        svc.publish_draft(first["id"])

    # Approve both, publish first, verify second hits daily rate limit.
    svc.review_draft(first["id"], DraftReviewRequest(action="approve", reviewer_note="Helpful and clear"))
    svc.review_draft(
        second["id"],
        DraftReviewRequest(action="approve", edited_reply="Here is a structured checklist to simplify your workflow."),
    )
    published = svc.publish_draft(first["id"])
    assert published["status"] == "published"
    assert published["external_comment_id"].startswith("t1_sim_")

    with pytest.raises(RateLimitError):
        svc.publish_draft(second["id"])

    lead = svc.create_lead(
        campaign["id"],
        LeadCreate(discussion_id=first["discussion_id"], handle="ops_builder", interest_level="high"),
    )
    assert lead["status"] == "new"

    analytics = svc.get_analytics(campaign["id"])
    assert analytics["leads_total"] == 1
    assert analytics["drafts_by_status"]["published"] == 1
