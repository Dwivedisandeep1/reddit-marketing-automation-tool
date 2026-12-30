"""Reddit API connector with OAuth client-credentials support and local sample mode."""

from __future__ import annotations

import base64
import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from app.config import Settings


@dataclass(frozen=True)
class RedditPost:
    external_id: str
    subreddit: str
    title: str
    body: str
    author: str
    url: str
    score: int
    num_comments: int


SAMPLE_POSTS: list[RedditPost] = [
    RedditPost(
        external_id="t3_demo101",
        subreddit="saas",
        title="How are you automating repetitive customer onboarding reports?",
        body="Our team spends 6 hours every week compiling onboarding checklists and emailing status summaries. Looking for a practical workflow automation tool or database dashboard recommendation.",
        author="ops_builder",
        url="https://reddit.com/r/saas/comments/demo101",
        score=42,
        num_comments=17,
    ),
    RedditPost(
        external_id="t3_demo102",
        subreddit="entrepreneur",
        title="Struggling to turn blog posts into social media threads consistently",
        body="We publish two deep-dive articles per month, then struggle to repurpose them for LinkedIn and X. Any reliable content automation workflow that keeps our brand voice?",
        author="founder_maya",
        url="https://reddit.com/r/entrepreneur/comments/demo102",
        score=68,
        num_comments=29,
    ),
    RedditPost(
        external_id="t3_demo103",
        subreddit="analytics",
        title="Best way for non-technical managers to query SQLite and Postgres?",
        body="Stakeholders keep pinging data engineers for simple weekly counts. Is there an alternative to writing ad-hoc SQL queries manually for every request?",
        author="bi_lead_sam",
        url="https://reddit.com/r/analytics/comments/demo103",
        score=54,
        num_comments=21,
    ),
    RedditPost(
        external_id="t3_demo104",
        subreddit="smallbusiness",
        title="Recommended way to connect CRM webhooks to internal Slack alerts?",
        body="Looking to automate lead notifications and follow-up tasks whenever a new form comes in. Tired of fragile manual spreadsheets.",
        author="studio_owner_rj",
        url="https://reddit.com/r/smallbusiness/comments/demo104",
        score=31,
        num_comments=12,
    ),
    RedditPost(
        external_id="t3_demo105",
        subreddit="saas",
        title="Favorite coffee machine for a remote desk setup?",
        body="Not really business software related, just upgrading my home office espresso station this weekend.",
        author="caffeinated_dev",
        url="https://reddit.com/r/saas/comments/demo105",
        score=19,
        num_comments=8,
    ),
]


class RedditClient:
    """Official Reddit API adapter with automatic offline mock fallback."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._access_token: str | None = None

    @property
    def live_enabled(self) -> bool:
        return (
            self.settings.reddit_mode == "live"
            and bool(self.settings.reddit_client_id)
            and bool(self.settings.reddit_client_secret)
        )

    def _fetch_token(self) -> str:
        if self._access_token:
            return self._access_token
        creds = f"{self.settings.reddit_client_id}:{self.settings.reddit_client_secret}".encode("utf-8")
        auth_header = base64.b64encode(creds).decode("ascii")
        data = urllib.parse.urlencode({"grant_type": "client_credentials"}).encode("utf-8")
        req = urllib.request.Request(
            "https://www.reddit.com/api/v1/access_token",
            data=data,
            headers={
                "Authorization": f"Basic {auth_header}",
                "User-Agent": self.settings.reddit_user_agent,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        self._access_token = payload["access_token"]
        return self._access_token

    def search_subreddit(self, subreddit: str, keywords: list[str], limit: int = 10) -> list[RedditPost]:
        normalized = subreddit.strip().lstrip("r/").lower()
        if not self.live_enabled:
            matched = [p for p in SAMPLE_POSTS if p.subreddit.lower() == normalized]
            if not matched:
                return [p for p in SAMPLE_POSTS[:limit]]
            return matched[:limit]

        token = self._fetch_token()
        query = urllib.parse.quote(" OR ".join(keywords))
        url = f"https://oauth.reddit.com/r/{normalized}/search?q={query}&restrict_sr=1&sort=new&limit={limit}"
        req = urllib.request.Request(
            url,
            headers={
                "Authorization": f"Bearer {token}",
                "User-Agent": self.settings.reddit_user_agent,
            },
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload: dict[str, Any] = json.loads(resp.read().decode("utf-8"))
        posts: list[RedditPost] = []
        for child in payload.get("data", {}).get("children", []):
            item = child.get("data", {})
            posts.append(
                RedditPost(
                    external_id=str(item.get("name", item.get("id", ""))),
                    subreddit=str(item.get("subreddit", normalized)),
                    title=str(item.get("title", "")),
                    body=str(item.get("selftext", "")),
                    author=str(item.get("author", "unknown")),
                    url=f"https://reddit.com{item.get('permalink', '')}",
                    score=int(item.get("score", 0)),
                    num_comments=int(item.get("num_comments", 0)),
                )
            )
        return posts

    def publish_comment(self, thing_id: str, text: str) -> str:
        if not self.live_enabled:
            return f"t1_sim_{thing_id.removeprefix('t3_')}"
        token = self._fetch_token()
        data = urllib.parse.urlencode({"api_type": "json", "thing_id": thing_id, "text": text}).encode("utf-8")
        req = urllib.request.Request(
            "https://oauth.reddit.com/api/comment",
            data=data,
            headers={
                "Authorization": f"Bearer {token}",
                "User-Agent": self.settings.reddit_user_agent,
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        things = payload.get("json", {}).get("data", {}).get("things", [])
        if things:
            return str(things[0].get("data", {}).get("name", ""))
        return ""
