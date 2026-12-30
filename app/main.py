"""FastAPI entrypoint for the Reddit Marketing Automation Tool."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse

from app.config import get_settings
from app.db import Database
from app.schemas import CampaignCreate, DiscoveryRequest, DraftReviewRequest, LeadCreate
from app.services.campaign_service import CampaignService, RateLimitError

settings = get_settings()
db = Database(settings.database_path)
service = CampaignService(db=db, settings=settings)

app = FastAPI(
    title="Reddit Marketing Automation Tool",
    description=(
        "Campaign management, audience discovery, relevance scoring, and human-reviewed "
        "outreach workflows for Reddit."
    ),
    version="1.0.0",
)

STATIC_INDEX = Path(__file__).parent / "static" / "index.html"


@app.get("/")
def home() -> FileResponse:
    return FileResponse(STATIC_INDEX)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "live" if service.reddit_client.live_enabled else "mock"}


@app.post("/api/campaigns", status_code=201)
def create_campaign(payload: CampaignCreate) -> dict:
    return service.create_campaign(payload)


@app.get("/api/campaigns")
def list_campaigns() -> list[dict]:
    return service.list_campaigns()


@app.get("/api/campaigns/{campaign_id}")
def get_campaign(campaign_id: int) -> dict:
    try:
        return service.get_campaign(campaign_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/campaigns/{campaign_id}/discover")
def run_discovery(campaign_id: int, payload: DiscoveryRequest) -> dict:
    try:
        return service.run_discovery(
            campaign_id=campaign_id,
            limit_per_subreddit=payload.limit_per_subreddit,
            min_relevance=payload.min_relevance,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/campaigns/{campaign_id}/discussions")
def list_discussions(campaign_id: int, status: str | None = Query(default=None)) -> list[dict]:
    try:
        service.get_campaign(campaign_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return service.list_discussions(campaign_id, status=status)


@app.get("/api/drafts")
def list_drafts(
    campaign_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
) -> list[dict]:
    return service.list_drafts(campaign_id=campaign_id, status=status)


@app.post("/api/drafts/{draft_id}/review")
def review_draft(draft_id: int, payload: DraftReviewRequest) -> dict:
    try:
        return service.review_draft(draft_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/drafts/{draft_id}/publish")
def publish_draft(draft_id: int) -> dict:
    try:
        return service.publish_draft(draft_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc


@app.post("/api/campaigns/{campaign_id}/leads", status_code=201)
def create_lead(campaign_id: int, payload: LeadCreate) -> dict:
    try:
        return service.create_lead(campaign_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/campaigns/{campaign_id}/analytics")
def get_analytics(campaign_id: int) -> dict:
    try:
        return service.get_analytics(campaign_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
