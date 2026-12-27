# Krikbuzz Live — Architecture Overview

## Overview

Krikbuzz Live is separated into an independent React SPA frontend and a Django REST + Channels backend.

- **Frontend (`frontend/`)**: React + Vite + JavaScript + Tailwind CSS + React Router.
- **Backend (`backend/`)**: Django (`config` project) + Django REST Framework + SimpleJWT + Django Channels (Daphne ASGI) + PostgreSQL + Redis.

## Backend Modules

- `accounts` — Authentication, user accounts, and SimpleJWT token endpoints (`/api/auth/`).
- `matches` — Cricket match centre, fixtures, live scoreboard APIs (`/api/matches/`), and real-time match WebSocket consumer (`/ws?matchId=<id>&since=<seq>`).
- `predictions` — Fan prediction polls and leaderboards (`/api/predictions/`).
- `chat` — Match chat REST APIs (`/api/chat/`) and WebSocket consumer (`ws/chat/<match_id>/`).
- `ai_services` — Gemini API match insights integration planned for a later phase (`/api/ai/`).

## Realtime & ASGI Flow

`config/asgi.py` configures `ProtocolTypeRouter`:
- `http` -> Standard Django ASGI application (`get_asgi_application()`).
- `websocket` -> `AllowedHostsOriginValidator` + `AuthMiddlewareStack` + `URLRouter` using `config/routing.py` and Redis (`channels_redis.core.RedisChannelLayer`).

### Live Match WebSocket (`/ws?matchId=<id>&since=<seq>`)

- **Access**: Public read-only access for any valid `Match` (`matchId`). Client write operations over WebSocket are rejected with a structured error (`forbidden_action`).
- **Validation**:
  - Invalid/missing `matchId` or invalid/negative `since` closes the connection with code `4400`.
  - Unknown `matchId` closes the connection with code `4404`.
  - Invalid JSON or unsupported client messages return `{"type": "error", "code": "...", "detail": "..."}` without dropping the connection.
- **Replay & Deduplication**:
  - On `connect()`, the consumer joins group `match_<matchId>` before querying `BallDelivery` rows where `match_sequence > since`.
  - Missed deliveries are replayed in ascending global `match_sequence` order (`seq`) before live events are flushed, deduplicating by `seq`.
- **Event Format** (broadcast after PostgreSQL `transaction.on_commit`):
  ```json
  {
    "type": "ball",
    "seq": 123,
    "delivery": {
      "id": 123,
      "innings": 2,
      "innings_number": 2,
      "sequence_number": 1,
      "over_number": 0,
      "ball_number": 1,
      "runs": 4,
      "extras": 0,
      "extra_type": "none",
      "is_legal_delivery": true,
      "is_wicket": false,
      "wicket_details": null,
      "commentary": "Four through covers",
      "timestamp": "2026-12-25T13:00:00Z"
    },
    "scoreboard": {
      "match_id": 1,
      "status": "live",
      "current_innings_id": 2,
      "innings_id": 2,
      "innings_number": 2,
      "batting_team": "Australia",
      "bowling_team": "India",
      "total_runs": 4,
      "wickets": 0,
      "legal_balls": 1,
      "overs": "0.1",
      "run_rate": 24.0
    }
  }
  ```
