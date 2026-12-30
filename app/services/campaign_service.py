"""Campaign lifecycle orchestration, approval gating, rate limits, and analytics."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from app.config import Settings
from app.connectors.reddit_client import RedditClient
from app.db import Database, utc_now
from app.schemas import CampaignCreate, DraftReviewRequest, LeadCreate
from app.services.content_generator import DraftGenerator, ensure_disclosure
from app.services.discovery import score_post


class RateLimitError(RuntimeError):
    pass


class CampaignService:
    def __init__(
        self,
        db: Database,
        settings: Settings,
        reddit_client: RedditClient | None = None,
        draft_generator: DraftGenerator | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.reddit_client = reddit_client or RedditClient(settings)
        self.draft_generator = draft_generator or DraftGenerator(settings)

    def create_campaign(self, payload: CampaignCreate) -> dict[str, Any]:
        subreddits = [s.strip().lstrip("r/").lower() for s in payload.subreddits if s.strip()]
        keywords = [k.strip().lower() for k in payload.keywords if k.strip()]
        now = utc_now()
        with self.db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO campaigns (
                    name, product_name, product_summary, product_url,
                    subreddits_json, keywords_json, daily_limit, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?)
                """,
                (
                    payload.name,
                    payload.product_name,
                    payload.product_summary,
                    payload.product_url,
                    json.dumps(subreddits),
                    json.dumps(keywords),
                    payload.daily_limit,
                    now,
                ),
            )
            campaign_id = int(cur.lastrowid)
        self.db.log_event("campaign_created", {"name": payload.name}, campaign_id=campaign_id)
        return self.get_campaign(campaign_id)

    def list_campaigns(self) -> list[dict[str, Any]]:
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM campaigns ORDER BY id DESC").fetchall()
        return [self._serialize_campaign(row) for row in rows]

    def get_campaign(self, campaign_id: int) -> dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM campaigns WHERE id = ?", (campaign_id,)).fetchone()
        if row is None:
            raise KeyError(f"Campaign {campaign_id} not found")
        return self._serialize_campaign(row)

    def run_discovery(
        self,
        campaign_id: int,
        limit_per_subreddit: int = 10,
        min_relevance: float | None = None,
    ) -> dict[str, Any]:
        campaign = self.get_campaign(campaign_id)
        threshold = self.settings.min_relevance_score if min_relevance is None else min_relevance
        discovered = 0
        drafts_created = 0

        for subreddit in campaign["subreddits"]:
            posts = self.reddit_client.search_subreddit(
                subreddit=subreddit,
                keywords=campaign["keywords"],
                limit=limit_per_subreddit,
            )
            for post in posts:
                scored = score_post(post, campaign["keywords"], campaign["product_summary"])
                now = utc_now()
                with self.db.connect() as conn:
                    existing = conn.execute(
                        "SELECT id FROM discussions WHERE campaign_id = ? AND external_id = ?",
                        (campaign_id, post.external_id),
                    ).fetchone()
                    if existing:
                        continue
                    status = "queued" if scored.relevance_score >= threshold else "ignored"
                    cur = conn.execute(
                        """
                        INSERT INTO discussions (
                            campaign_id, external_id, subreddit, title, body, author, url,
                            score, num_comments, relevance_score, intent_label,
                            matched_keywords_json, status, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            campaign_id,
                            post.external_id,
                            post.subreddit,
                            post.title,
                            post.body,
                            post.author,
                            post.url,
                            post.score,
                            post.num_comments,
                            scored.relevance_score,
                            scored.intent_label,
                            json.dumps(scored.matched_keywords),
                            status,
                            now,
                        ),
                    )
                    discussion_id = int(cur.lastrowid)
                    discovered += 1

                if scored.relevance_score >= threshold:
                    reply = self.draft_generator.generate_reply(
                        product_name=campaign["product_name"],
                        product_summary=campaign["product_summary"],
                        product_url=campaign["product_url"],
                        post_title=post.title,
                        post_body=post.body,
                        matched_keywords=scored.matched_keywords,
                        intent_label=scored.intent_label,
                    )
                    with self.db.connect() as conn:
                        conn.execute(
                            """
                            INSERT INTO outreach_drafts (
                                campaign_id, discussion_id, reply_text, includes_disclosure,
                                status, created_at, updated_at
                            ) VALUES (?, ?, ?, 1, 'pending_review', ?, ?)
                            """,
                            (campaign_id, discussion_id, reply, now, now),
                        )
                    drafts_created += 1

        result = {
            "campaign_id": campaign_id,
            "mode": "live" if self.reddit_client.live_enabled else "mock",
            "discussions_discovered": discovered,
            "drafts_created": drafts_created,
            "min_relevance": threshold,
        }
        self.db.log_event("discovery_completed", result, campaign_id=campaign_id)
        return result

    def list_discussions(self, campaign_id: int, status: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM discussions WHERE campaign_id = ?"
        params: list[Any] = [campaign_id]
        if status:
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY relevance_score DESC, id DESC"
        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [
            {
                **dict(row),
                "matched_keywords": json.loads(row["matched_keywords_json"]),
            }
            for row in rows
        ]

    def list_drafts(self, campaign_id: int | None = None, status: str | None = None) -> list[dict[str, Any]]:
        query = """
            SELECT d.*, disc.title AS discussion_title, disc.subreddit, disc.url AS discussion_url,
                   disc.relevance_score, disc.intent_label
            FROM outreach_drafts d
            JOIN discussions disc ON disc.id = d.discussion_id
            WHERE 1=1
        """
        params: list[Any] = []
        if campaign_id is not None:
            query += " AND d.campaign_id = ?"
            params.append(campaign_id)
        if status:
            query += " AND d.status = ?"
            params.append(status)
        query += " ORDER BY d.id DESC"
        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def review_draft(self, draft_id: int, payload: DraftReviewRequest) -> dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM outreach_drafts WHERE id = ?", (draft_id,)).fetchone()
            if row is None:
                raise KeyError(f"Draft {draft_id} not found")
            campaign = conn.execute("SELECT product_name FROM campaigns WHERE id = ?", (row["campaign_id"],)).fetchone()
            new_status = "approved" if payload.action == "approve" else "rejected"
            reply_text = payload.edited_reply if payload.edited_reply else row["reply_text"]
            if new_status == "approved":
                reply_text = ensure_disclosure(reply_text, campaign["product_name"])
            conn.execute(
                """
                UPDATE outreach_drafts
                SET reply_text = ?, status = ?, reviewer_note = ?, updated_at = ?
                WHERE id = ?
                """,
                (reply_text, new_status, payload.reviewer_note, utc_now(), draft_id),
            )
            updated = conn.execute("SELECT * FROM outreach_drafts WHERE id = ?", (draft_id,)).fetchone()
        self.db.log_event("draft_reviewed", {"draft_id": draft_id, "status": new_status}, campaign_id=row["campaign_id"])
        return dict(updated)

    def publish_draft(self, draft_id: int) -> dict[str, Any]:
        with self.db.connect() as conn:
            row = conn.execute(
                """
                SELECT d.*, disc.external_id AS thing_id, c.daily_limit
                FROM outreach_drafts d
                JOIN discussions disc ON disc.id = d.discussion_id
                JOIN campaigns c ON c.id = d.campaign_id
                WHERE d.id = ?
                """,
                (draft_id,),
            ).fetchone()
            if row is None:
                raise KeyError(f"Draft {draft_id} not found")
            if row["status"] != "approved":
                raise ValueError("Only approved drafts can be published.")

            today_prefix = datetime.now(timezone.utc).date().isoformat()
            sent_today = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM outreach_drafts
                WHERE campaign_id = ? AND status = 'published' AND published_at LIKE ?
                """,
                (row["campaign_id"], f"{today_prefix}%"),
            ).fetchone()["cnt"]
            if int(sent_today) >= int(row["daily_limit"]):
                raise RateLimitError(f"Daily publish limit ({row['daily_limit']}) reached for campaign.")

        comment_id = self.reddit_client.publish_comment(row["thing_id"], row["reply_text"])
        now = utc_now()
        with self.db.connect() as conn:
            conn.execute(
                """
                UPDATE outreach_drafts
                SET status = 'published', external_comment_id = ?, published_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (comment_id, now, now, draft_id),
            )
            conn.execute(
                "UPDATE discussions SET status = 'engaged' WHERE id = ?",
                (row["discussion_id"],),
            )
            updated = conn.execute("SELECT * FROM outreach_drafts WHERE id = ?", (draft_id,)).fetchone()
        self.db.log_event(
            "draft_published",
            {"draft_id": draft_id, "external_comment_id": comment_id},
            campaign_id=row["campaign_id"],
        )
        return dict(updated)

    def create_lead(self, campaign_id: int, payload: LeadCreate) -> dict[str, Any]:
        with self.db.connect() as conn:
            disc = conn.execute(
                "SELECT id, subreddit FROM discussions WHERE id = ? AND campaign_id = ?",
                (payload.discussion_id, campaign_id),
            ).fetchone()
            if disc is None:
                raise KeyError(f"Discussion {payload.discussion_id} not found in campaign {campaign_id}")
            cur = conn.execute(
                """
                INSERT INTO leads (
                    campaign_id, discussion_id, handle, source_subreddit,
                    interest_level, notes, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'new', ?)
                """,
                (
                    campaign_id,
                    payload.discussion_id,
                    payload.handle,
                    disc["subreddit"],
                    payload.interest_level,
                    payload.notes,
                    utc_now(),
                ),
            )
            lead_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
        self.db.log_event("lead_created", {"lead_id": lead_id, "handle": payload.handle}, campaign_id=campaign_id)
        return dict(row)

    def get_analytics(self, campaign_id: int) -> dict[str, Any]:
        self.get_campaign(campaign_id)
        with self.db.connect() as conn:
            disc_total = conn.execute(
                "SELECT COUNT(*) AS cnt FROM discussions WHERE campaign_id = ?", (campaign_id,)
            ).fetchone()["cnt"]
            avg_rel = conn.execute(
                "SELECT COALESCE(AVG(relevance_score), 0.0) AS val FROM discussions WHERE campaign_id = ?",
                (campaign_id,),
            ).fetchone()["val"]
            status_rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM outreach_drafts WHERE campaign_id = ? GROUP BY status",
                (campaign_id,),
            ).fetchall()
            leads_total = conn.execute(
                "SELECT COUNT(*) AS cnt FROM leads WHERE campaign_id = ?", (campaign_id,)
            ).fetchone()["cnt"]
        draft_counts = {row["status"]: int(row["cnt"]) for row in status_rows}
        return {
            "campaign_id": campaign_id,
            "discussions_total": int(disc_total),
            "average_relevance": round(float(avg_rel), 3),
            "drafts_by_status": draft_counts,
            "leads_total": int(leads_total),
        }

    @staticmethod
    def _serialize_campaign(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "product_name": row["product_name"],
            "product_summary": row["product_summary"],
            "product_url": row["product_url"],
            "subreddits": json.loads(row["subreddits_json"]),
            "keywords": json.loads(row["keywords_json"]),
            "daily_limit": row["daily_limit"],
            "status": row["status"],
            "created_at": row["created_at"],
        }
