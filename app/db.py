"""SQLite persistence layer for campaigns, discussions, drafts, leads, and audit logs."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self, path: str = "data/reddit_automation.db") -> None:
        self.path = path
        if path != ":memory:":
            parent = os.path.dirname(path)
            if parent:
                os.makedirs(parent, exist_ok=True)
        self._conn: sqlite3.Connection | None = None
        if path == ":memory:":
            self._conn = sqlite3.connect(":memory:", check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        if self._conn is not None:
            yield self._conn
            self._conn.commit()
            return
        conn = sqlite3.connect(self.path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS campaigns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    product_name TEXT NOT NULL,
                    product_summary TEXT NOT NULL,
                    product_url TEXT NOT NULL DEFAULT '',
                    subreddits_json TEXT NOT NULL,
                    keywords_json TEXT NOT NULL,
                    daily_limit INTEGER NOT NULL DEFAULT 10,
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS discussions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    campaign_id INTEGER NOT NULL,
                    external_id TEXT NOT NULL,
                    subreddit TEXT NOT NULL,
                    title TEXT NOT NULL,
                    body TEXT NOT NULL,
                    author TEXT NOT NULL,
                    url TEXT NOT NULL,
                    score INTEGER NOT NULL DEFAULT 0,
                    num_comments INTEGER NOT NULL DEFAULT 0,
                    relevance_score REAL NOT NULL DEFAULT 0.0,
                    intent_label TEXT NOT NULL DEFAULT 'informational',
                    matched_keywords_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'discovered',
                    created_at TEXT NOT NULL,
                    UNIQUE(campaign_id, external_id),
                    FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS outreach_drafts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    campaign_id INTEGER NOT NULL,
                    discussion_id INTEGER NOT NULL,
                    reply_text TEXT NOT NULL,
                    includes_disclosure INTEGER NOT NULL DEFAULT 1,
                    status TEXT NOT NULL DEFAULT 'pending_review',
                    reviewer_note TEXT NOT NULL DEFAULT '',
                    external_comment_id TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    published_at TEXT,
                    FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE,
                    FOREIGN KEY (discussion_id) REFERENCES discussions(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS leads (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    campaign_id INTEGER NOT NULL,
                    discussion_id INTEGER NOT NULL,
                    handle TEXT NOT NULL,
                    source_subreddit TEXT NOT NULL,
                    interest_level TEXT NOT NULL DEFAULT 'medium',
                    notes TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'new',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE,
                    FOREIGN KEY (discussion_id) REFERENCES discussions(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS activity_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    campaign_id INTEGER,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                """
            )

    def log_event(self, event_type: str, payload: dict[str, Any], campaign_id: int | None = None) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO activity_logs (campaign_id, event_type, payload_json, created_at) VALUES (?, ?, ?, ?)",
                (campaign_id, event_type, json.dumps(payload), utc_now()),
            )
