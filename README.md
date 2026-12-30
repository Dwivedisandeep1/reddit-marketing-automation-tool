# Reddit Marketing Automation Tool

Automation platform for Reddit-based marketing campaigns featuring audience discovery, intent and relevance scoring, value-first reply drafting, human-in-the-loop review, rate-limited publishing, and lead tracking.

## Architecture

```mermaid
flowchart LR
    UI["Web Console / REST API"] --> CS["Campaign Service"]
    CS --> RC["Reddit OAuth Connector\n(live or mock mode)"]
    CS --> DS["Discovery & Intent Scorer"]
    CS --> DG["Draft Generator\n(HTTP LLM or local engine)"]
    CS --> DB["SQLite Store\n(campaigns, drafts, leads, logs)"]
    CS --> RQ["Human Review Queue"]
    RQ -->|"approved + rate-limit check"| RC
```

## Key Features

- **Campaign Management:** Define target subreddits, keywords, product context, and per-campaign daily publishing limits.
- **Audience Discovery & Scoring:** Scores threads using keyword coverage, product-summary overlap, problem/intent phrases, and engagement signals.
- **Transparent Draft Generation:** Generates concise, problem-first reply drafts with mandatory product affiliation disclosure.
- **Human-in-the-Loop Approval:** Drafts stay in `pending_review` until explicitly approved (with optional edits) or rejected before publishing.
- **Official API Adapter + Local Mode:** Supports Reddit OAuth `client_credentials` when configured (`REDDIT_MODE=live`) and ships with an offline simulation mode (`REDDIT_MODE=mock`) for local development and testing.
- **Lead & Campaign Analytics:** Track engaged threads, captured leads, interest levels, and draft status metrics.

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

Open `http://localhost:8000` for the web console or `http://localhost:8000/docs` for interactive API docs.

## Core Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/campaigns` | Create a new marketing campaign |
| `GET` | `/api/campaigns` | List campaigns |
| `POST` | `/api/campaigns/{id}/discover` | Discover discussions and generate drafts |
| `GET` | `/api/campaigns/{id}/discussions` | List scored discussions |
| `GET` | `/api/drafts` | View outreach review queue |
| `POST` | `/api/drafts/{id}/review` | Approve or reject a draft |
| `POST` | `/api/drafts/{id}/publish` | Publish an approved draft (rate-limited) |
| `POST` | `/api/campaigns/{id}/leads` | Capture a lead from a discussion |
| `GET` | `/api/campaigns/{id}/analytics` | Retrieve campaign analytics summary |

## Running Tests

```bash
pytest -v
```

## Environment Variables

See `.env.example` for Reddit OAuth credentials, optional external LLM endpoint settings, rate-limit defaults, and minimum relevance threshold.

## License

MIT — Copyright (c) 2026 Sandeep Dwivedi.
