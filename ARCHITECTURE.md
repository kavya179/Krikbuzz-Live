# Krikbuzz Live — System Architecture

This document describes the production-style architecture of **Krikbuzz Live** (`frontend/` + `backend/`), including REST and WebSocket communication, PostgreSQL schema relationships, deterministic prediction scoring, SportScore cricket data integration, and grounded Gemini AI features.

---

## 1. System Architecture Diagram

```mermaid
flowchart LR
    User["Fan / Admin Browser"] --> React["React 19 + Vite + Tailwind SPA"]
    React -->|"HTTP JSON + JWT Bearer"| Daphne["Daphne ASGI Server (Django 6 + DRF)"]
    React -->|"WebSocket /ws & /ws/chat/:id/"| Daphne
    Daphne --> PG["PostgreSQL (Matches, Innings, Balls, Predictions, Chat, Users)"]
    Daphne --> CacheLayer["Django Cache & Channel Layer (In-Memory locally / Redis in Prod)"]
    Daphne -->|"User-Agent: KrikbuzzLive/1.0 (60s TTL Cache)"| SportScore["SportScore Cricket API"]
    Daphne -->|"Server-Side Only (GEMINI_API_KEY)"| Gemini["Google Gemini API (gemini-2.5-flash)"]
```

---

## 2. Frontend / Backend Communication

- **Frontend (`frontend/`)**: Single-page React application built with Vite and styled cleanly with Tailwind CSS.
  - Access tokens are stored strictly in memory (`frontend/src/services/api.js`), while refresh tokens live in per-tab `sessionStorage` and automatically refresh via `POST /api/auth/token/refresh/` on 401 expiry.
  - Real-time match updates connect to `/ws?matchId=<id>&since=<seq>` and match chat connects read-only to `/ws/chat/<id>/?token=<access_token>`.
- **Backend (`backend/`)**: Django + Django REST Framework + SimpleJWT + Django Channels running on Daphne ASGI (`config/asgi.py`).
  - `ProtocolTypeRouter` splits `http` (Django WSGI/ASGI views) and `websocket` (`AllowedHostsOriginValidator` + JWT middleware + `URLRouter`).
  - `django-cors-headers` restricts cross-origin requests to explicitly configured `CORS_ALLOWED_ORIGINS`.

---

## 3. Database ER Diagram

```mermaid
erDiagram
    User ||--o{ Prediction : submits_over
    User ||--o{ DeliveryPrediction : submits_next_ball
    User ||--o{ LeaderboardEntry : ranks_on
    User ||--o{ ChatMessage : posts
    Match ||--o{ Innings : contains
    Match ||--o{ BallDelivery : records
    Match ||--o{ Prediction : hosts_over
    Match ||--o{ DeliveryPrediction : hosts_next_ball
    Match ||--o{ LeaderboardEntry : tracks
    Match ||--o{ ChatMessage : hosts
    Innings ||--o{ BallDelivery : tracks
    Innings ||--o{ Prediction : scores
    Innings ||--o{ DeliveryPrediction : targets
    BallDelivery ||--o| DeliveryPrediction : evaluates
```

---

## 4. Main Models and Relationships

- **`accounts.User`**: Custom email-based auth user (`name`, unique `email`, hashed `password`, server-enforced `role` in `{'fan', 'admin'}`).
- **`matches.Match`**: Fixture metadata (`team_a`, `team_b`, `status` `upcoming|live|completed`, `venue`, `start_time`, `current_innings` FK, `lineups` optional JSON, `is_simulating` concurrency guard, and computed `result` winner string).
- **`matches.Innings`**: Per-innings scoreboard (`match`, `innings_number` unique per match, `batting_team`, `bowling_team`, `total_runs`, `wickets`, `legal_balls`, derived `overs` from legal deliveries only, derived `run_rate`).
- **`matches.BallDelivery`**: Atomic ball record (`match`, `innings`, unique per-innings `sequence_number`, unique per-match `match_sequence` for global cross-innings replay, `over_number`, `ball_number`, `batsman`, `bowler`, `runs`, `extras`, `extra_type`, `is_wicket`, `wicket_details`, `commentary`, `commentary_status`, `scoreboard_snapshot`).
- **`predictions.Prediction`**: Over-bucket prediction (`user`, `match`, `innings`, `over_number`, `predicted_bucket` in `0-5 | 6-10 | 11+`, `is_locked`, `is_scored`, `points_awarded`). Unique constraint `(user, innings, over_number)`.
- **`predictions.DeliveryPrediction`**: Next-delivery prediction (`user`, `match`, `innings`, `target_sequence_number`, `predicted_outcome` across 9 outcomes `dot|1|2|3|4|6|wicket|wide|no_ball`, `is_locked`, `is_scored`, `actual_delivery` FK, `actual_outcome`, `is_correct`, `points_awarded`). Unique constraint `(user, innings, target_sequence_number)`.
- **`predictions.LeaderboardEntry`**: Match-level fan point accumulator (`match`, `user`, `total_points`, `scored_predictions`, `exact_hits`), aggregated for `/api/predictions/leaderboard/`.
- **`chat.ChatMessage`**: Moderated fan chat persisted per match (`match`, `user`, `text`, `created_at`).

---

## 5. REST API Architecture

- **Health**: `GET /api/health/` -> `{"status": "ok"}`
- **Auth (`/api/auth/`)**: `POST /api/auth/signup/`, `POST /api/auth/login/`, `GET /api/auth/me/`, SimpleJWT refresh/verify. Throttled on signup & login.
- **Matches (`/api/matches/`)**:
  - `GET /api/matches/`, `POST /api/matches/` (admin), `GET/PATCH /api/matches/<id>/`, `POST /api/matches/<id>/innings/` (admin)
  - `GET/POST /api/matches/<id>/balls/?since=<seq>` (public replay ordered by `match_sequence`; admin creation updates innings, predictions, WebSockets, and async AI commentary)
  - `POST /api/matches/<id>/simulate/` (admin atomic simulator with conflict lock returning `409`)
  - Real SportScore endpoints: `GET /api/matches/real/`, `GET /api/matches/real/<slug>/`
- **Predictions (`/api/matches/<id>/` & `/api/predictions/`)**:
  - Over predictions: `GET/POST /api/matches/<id>/predictions/`
  - Next-ball predictions: `GET/POST /api/matches/<id>/next-ball-predictions/`
  - Leaderboards & stats: `GET /api/matches/<id>/leaderboard/`, `GET /api/predictions/leaderboard/`, `GET /api/predictions/me/`
- **Chat**: `GET/POST /api/matches/<id>/chat/` (5 msg / 10s rate limit + fail-closed Gemini moderation rejecting unsafe messages with `HTTP 422`)
- **AI Services**: `POST /api/matches/<id>/ask/`, `POST /api/matches/real/<slug>/ask/`, `GET/POST /api/matches/<id>/summary/`

*(Core submission routes also resolve cleanly with or without trailing slashes.)*

---

## 6. WebSocket Event Flow

1. **Live Scoreboard Stream (`/ws?matchId=<id>&since=<seq>`)**:
   - Validates `matchId` (close `4400`/`4404` on invalid/missing) and non-negative `since`.
   - Joins channel group `match_<id>` *before* querying PostgreSQL `BallDelivery` rows with `match_sequence > since` so live events arriving mid-replay buffer cleanly in memory.
   - Drains missed deliveries in strictly ascending `match_sequence`, deduplicates `seq`, and flushes buffered live events before switching `replay_in_progress = False`.
   - Broadcasts occur inside `transaction.on_commit()` hooks so WebSocket viewers never see uncommitted rolls:
     - `{"type": "ball", "seq": ..., "delivery": {...}, "scoreboard": {...}}`
     - `{"type": "commentary", "delivery_id": ..., "match_sequence": ..., "commentary": ..., "commentary_status": "ready"|"failed"}`
     - `{"type": "match_status", "match_id": ..., "status": "completed", "scoreboard": {...}, "result": ...}`
   - Rejects client write attempts over WebSocket with structured JSON errors.
2. **Match Chat Stream (`/ws/chat/<match_id>/?token=<jwt>`)**:
   - Authenticates JWT token via `TokenAuthMiddleware` and verifies match existence (rejects anonymous / invalid match).
   - Read-only broadcast channel: direct client publishes over WebSocket are rejected (`websocket_write_forbidden`). Every message must pass the REST rate limiter and Gemini moderator on `POST /api/matches/<id>/chat/` before `transaction.on_commit()` broadcasts it.

---

## 7. Prediction Scoring Workflow

1. **Submission (`POST /api/matches/<id>/next-ball-predictions/`)**:
   - Restricted to `IsFanRole` (returns `401` anonymous, `403` admin).
   - Locks `Match` and `Innings` with `select_for_update()`. Rejects completed matches (`"This match has ended. New predictions are closed."`), active simulations, completed innings, past/already-recorded sequences, future deliveries beyond `next_seq`, and duplicates (`UniqueConstraint`).
2. **Evaluation (`process_delivery_predictions` inside `BallDeliveryCreateSerializer.create`)**:
   - Deterministically classifies the committed `BallDelivery` via `classify_delivery_outcome(delivery)` (never using Gemini): wicket > wide > no_ball > exact runs (`0, 1, 2, 3, 4, 6`).
   - Locks unscored `DeliveryPrediction` rows matching `(innings, target_sequence_number, is_scored=False)` via `select_for_update()`, marks `is_locked=True, is_scored=True`, awards `+10` if correct else `0`, and atomically increments `LeaderboardEntry` (`F()` expressions). Re-evaluation returns `0` (idempotent, no double scoring).
   - Over predictions lock automatically on the first ball of that over and score (`10` exact, `3` adjacent, `0` otherwise) after the 6th legal delivery.

---

## 8. SportScore Integration

- Implemented in `backend/matches/sportscore.py` with `User-Agent: KrikbuzzLive/1.0`.
- Proxies `/cricket/live/`, `/fixtures/?sport=cricket&date=YYYY-MM-DD`, and `/match/?sport=cricket&slug=<slug>`, caching upstream JSON in `CACHES['default']` for `60` seconds and surfacing `fetched_at` and `"Powered by SportScore"` attribution.
- Extracts ball-by-ball records strictly when SportScore includes `cricket_commentary.innings`. When `cricket_commentary` or `lineups` is `None` (common on free-tier SportScore feeds), Krikbuzz Live reports them honestly as unavailable and disables SportScore next-ball predictions rather than fabricating deliveries or players.

---

## 9. Gemini Integration

All Gemini calls live strictly on the backend (`backend/ai_services/client.py`), authenticated via `GEMINI_API_KEY` (`x-goog-api-key` header):
- **Non-blocking Ball Commentary (`commentary.py`)**: Background `ThreadPoolExecutor` generates 1 short line (`<= 25 words`) strictly from recorded delivery/scoreboard JSON after `transaction.on_commit`, updating `BallDelivery.commentary` and pushing a `commentary` WebSocket event.
- **Ask the Match (`ask.py`)**: Builds structured JSON from `Match`, `teams_and_lineups`, computed `scorecards`, `target_info`, `overs_summary`, `wickets`, and recent `deliveries` (supporting PostgreSQL matches and live/completed SportScore matches via `/api/matches/real/<slug>/ask/`) plus up to 8 turns of session Q&A `history`.
- **AI Match Summary (`summary.py`)**: Generates structured overview, batting/bowling performance, wickets, match situation, and 3 highlights, cached in Django cache by `(match.id, latest_seq, match.status)`.
- **Chat Moderation (`moderation.py`)**: Fail-closed safety classification returning HTTP `422` for abusive messages and `503` if Gemini is unavailable.

---

## 10. Important Technical Trade-Offs

- **Local Development without Redis/Docker**: Settings automatically switch between `InMemoryChannelLayer`/`LocMemCache` when `DJANGO_DEBUG=True` and `USE_REDIS=False`, and fail-fast require `REDIS_URL`, `DJANGO_SECRET_KEY`, `DB_PASSWORD`, and `DJANGO_ALLOWED_HOSTS` when `DEBUG=False`. Trade-off: multi-worker Daphne WebSockets require Redis (`USE_REDIS=True` in production).
- **Separate Simulated vs Real Match Flows**: Keeping PostgreSQL `Match`/`BallDelivery` fixtures separate from SportScore external matches preserves exact cricket delivery scoring integrity without ever fabricating external ball outcomes, while sharing common React presentation components (`ScorecardPanel`, `AskMatchPanel`).
- **REST Write + WebSocket Broadcast for Chat**: Routing chat writes exclusively through `POST /api/matches/<id>/chat/` guarantees atomic rate limiting, Gemini moderation, and PostgreSQL persistence before any WebSocket broadcast occurs.
