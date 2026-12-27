# Krikbuzz-Live

A real-time cricket match centre featuring live scores, ball-by-ball commentary, AI-powered match insights, fan predictions, leaderboards, and interactive chat using React, Django, WebSockets, PostgreSQL, and Redis.

## Project Structure

```text
Krikbuzz-Live/
├── backend/
│   ├── config/          # Django project settings, ASGI, URL & WebSocket routing
│   ├── accounts/        # Authentication & SimpleJWT routes
│   ├── matches/         # Match centre & scoreboard app
│   ├── predictions/     # Fan predictions app
│   ├── chat/            # REST & WebSocket match chat app
│   ├── ai_services/     # Gemini AI integration (later phase)
│   ├── .env.example
│   ├── manage.py
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/  # Layout, Navbar, Footer, Loading
│   │   ├── pages/       # HomePage, LoginPage, SignupPage, MatchDetailsPage
│   │   └── services/    # API client helpers
│   ├── .env.example
│   ├── package.json
│   └── vite.config.js
├── docs/
│   └── architecture.md
├── .gitignore
└── README.md
```

## Prerequisites

- Python 3.12+
- Node.js 20+ and npm
- PostgreSQL 15+
- Redis 7+ (optional locally; required in production for multi-instance WebSockets and shared SportScore caching)

## Environment Setup

### 1. Backend (`backend/.env`)

Copy `backend/.env.example` to `backend/.env` and update values for your local PostgreSQL instance:

```powershell
Copy-Item backend\.env.example backend\.env
```

Local Windows development defaults (`DJANGO_DEBUG=True`, `USE_REDIS=False`) use Django's `InMemoryChannelLayer` and `LocMemCache`, so you can run the app and all tests without installing Redis or Docker.

Key environment variables:
- `DJANGO_DEBUG` — defaults to `False` if omitted; set `True` only for local development
- `DJANGO_SECRET_KEY` — **required** cryptographically random key in production (`DEBUG=False`)
- `DJANGO_ALLOWED_HOSTS` — **required** comma-separated hostnames in production (wildcard `*` rejected)
- `CORS_ALLOWED_ORIGINS` & `CSRF_TRUSTED_ORIGINS` — comma-separated frontend origins
- `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` — PostgreSQL credentials (`DB_PASSWORD` required when `DEBUG=False`)
- `USE_REDIS` & `REDIS_URL` — `RedisCache` and `RedisChannelLayer` are automatically enabled when `DJANGO_DEBUG=False` (`REDIS_URL` required in production) or when `USE_REDIS=True`
- `THROTTLE_AUTH_SIGNUP`, `THROTTLE_AUTH_LOGIN`, `THROTTLE_AI_ASK` — DRF rate limits (defaults: `10/hour`, `20/minute`, `20/hour`)
- `DJANGO_SECURE_SSL_REDIRECT`, `DJANGO_SESSION_COOKIE_SECURE`, `DJANGO_CSRF_COOKIE_SECURE`, `DJANGO_SECURE_HSTS_SECONDS` — production HTTPS/proxy hardening (enabled automatically when `DEBUG=False`)
- `GEMINI_API_KEY`, `GEMINI_MODEL` — Gemini API credentials for moderation, live commentary, and Ask the Match

### 2. Frontend (`frontend/.env`)

Copy `frontend/.env.example` to `frontend/.env` (optional locally; `api.js` defaults to `http://127.0.0.1:8000/api` and `ws://127.0.0.1:8000/ws`):

```powershell
Copy-Item frontend\.env.example frontend\.env
```

## Installation & Running (Windows Local)

### Backend (Django + ASGI / Channels)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py check
python manage.py migrate
daphne -b 127.0.0.1 -p 8000 config.asgi:application
```

*(You can also use `python manage.py runserver` during development; `daphne` is registered in `INSTALLED_APPS`.)*

### Production Deployment Notes

1. Set `DJANGO_DEBUG=False` and configure strong `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `DB_PASSWORD`, and `REDIS_URL`.
2. Collect static files for WhiteNoise serving:
   ```powershell
   python manage.py collectstatic --noinput
   ```
3. Verify production configuration before starting Daphne:
   ```powershell
   python manage.py check --deploy
   ```
4. Build the React bundle (`cd frontend && npm run build`) and serve `frontend/dist/` behind HTTPS alongside your ASGI backend (`daphne -b 0.0.0.0 -p 8000 config.asgi:application`).

Verify backend health endpoint:
- `GET http://127.0.0.1:8000/api/health/` -> `{"status": "ok"}`

## Authentication API Endpoints

Base path: `/api/auth/`

### 1. Signup — `POST /api/auth/signup/`

Creates a new user with the `fan` role (any client-supplied `role` is ignored) and returns JWT tokens plus user details.

Request body:
```json
{
  "name": "Virat Fan",
  "email": "fan@example.com",
  "password": "StrongPassword#123"
}
```

Response (`201 Created`):
```json
{
  "access": "<jwt_access_token>",
  "refresh": "<jwt_refresh_token>",
  "user": {
    "id": 1,
    "name": "Virat Fan",
    "email": "fan@example.com",
    "role": "fan",
    "date_joined": "2026-12-25T10:30:00Z"
  }
}
```

### 2. Login — `POST /api/auth/login/`

Authenticates a user with email and password.

Request body:
```json
{
  "email": "fan@example.com",
  "password": "StrongPassword#123"
}
```

Response (`200 OK`): returns `{ "access", "refresh", "user" }`. Returns `401 Unauthorized` on invalid credentials.

### 3. Current User Profile — `GET /api/auth/me/`

Requires header `Authorization: Bearer <access_token>`.

Response (`200 OK`):
```json
{
  "id": 1,
  "name": "Virat Fan",
  "email": "fan@example.com",
  "role": "fan",
  "date_joined": "2026-12-25T10:30:00Z"
}
```

`PATCH /api/auth/me/` allows updating `name` only (`role` and `email` are read-only).

### 4. Refresh Token — `POST /api/auth/token/refresh/`

Request body:
```json
{
  "refresh": "<jwt_refresh_token>"
}
```

## Real-Time Live Match WebSocket

- **Endpoint**: `ws://127.0.0.1:8000/ws?matchId=<id>&since=<seq>`
- **Access & Safety**: Public read-only live score stream for any valid match. Client write attempts over this WebSocket return `{"type": "error", "code": "forbidden_action", ...}` without crashing the connection. Invalid/missing `matchId` or negative/invalid `since` rejects with WebSocket close codes `4400` / `4404`.
- **Reconnect Replay**: On connection, missed deliveries with global match sequence `seq > since` (across innings) are replayed in ascending order before live events are sent.
- **Event Format** (broadcast after PostgreSQL transaction commit):
```json
{
  "type": "ball",
  "seq": 123,
  "delivery": { "...": "..." },
  "scoreboard": {
    "match_id": 1,
    "status": "live",
    "innings_number": 1,
    "batting_team": "India",
    "bowling_team": "Australia",
    "total_runs": 18,
    "wickets": 1,
    "legal_balls": 6,
    "overs": "1.0",
    "run_rate": 18.0
  }
}
```

*(Production/multi-instance WebSocket broadcasting uses Redis via `REDIS_URL`; isolated WebSocket tests run with `InMemoryChannelLayer`.)*

## Predictions & Leaderboard API Endpoints

### 1. Submit Over Prediction — `POST /api/matches/{id}/predictions/`

Requires authenticated user with `fan` role (`Authorization: Bearer <access_token>`). Predicts total runs for an unstarted over using buckets `0-5`, `6-10`, or `11+`. One prediction per fan per innings and over; locked automatically when the over begins.

Request body:
```json
{
  "predicted_bucket": "6-10",
  "over_number": 1
}
```

Response (`201 Created`):
```json
{
  "id": 1,
  "match": 1,
  "innings": 1,
  "innings_number": 1,
  "over_number": 1,
  "predicted_bucket": "6-10",
  "is_locked": false,
  "is_scored": false,
  "actual_runs": null,
  "actual_bucket": null,
  "points_awarded": 0,
  "created_at": "2026-12-25T13:45:00Z",
  "scored_at": null
}
```

### 2. Match Leaderboard — `GET /api/matches/{id}/leaderboard/`

Public endpoint returning fans ranked by `total_points` (10 points for exact bucket, 3 for adjacent bucket, 0 otherwise, updated after each completed over).

Response (`200 OK`):
```json
{
  "match_id": 1,
  "leaderboard": [
    {
      "rank": 1,
      "user_id": 2,
      "name": "Fan Bravo",
      "total_points": 13,
      "scored_predictions": 2,
      "exact_hits": 1,
      "updated_at": "2026-12-25T13:50:00Z"
    }
  ]
}
```

## Fan Chat & AI Moderation API Endpoints

### 1. Send Match Chat Message — `POST /api/matches/{id}/chat/`

Requires authenticated user with `fan` role (`Authorization: Bearer <access_token>`). Enforces a rate limit of 5 messages per user per 10 seconds (`429 Too Many Requests`), moderates content using the Gemini API (`GEMINI_API_KEY` + `GEMINI_MODEL`), persists approved messages in PostgreSQL, and broadcasts them to `/ws/chat/{id}/`.

Request body:
```json
{
  "text": "What a cover drive!"
}
```

Response (`201 Created`):
```json
{
  "id": 1,
  "match": 1,
  "user": {
    "id": 2,
    "name": "Chat Fan"
  },
  "text": "What a cover drive!",
  "created_at": "2026-12-25T14:00:00Z"
}
```

Error responses:
- `400 Bad Request`: empty/whitespace message or exceeds 500 characters
- `422 Unprocessable Entity`: rejected by AI moderation
- `429 Too Many Requests`: exceeds 5 messages per 10 seconds
- `503 Service Unavailable`: Gemini moderation unavailable (fails safely without persisting)

### 2. List Match Chat History — `GET /api/matches/{id}/chat/`

Public endpoint returning recent persisted chat messages for match `{id}` in chronological order.

## AI Commentary & Ask the Match

- **Automatic AI Ball Commentary**: When a ball delivery is recorded via `POST /api/matches/{id}/balls/` without manual `commentary`, a background worker generates one grounded commentary sentence from the delivery and scoreboard data and saves it to `BallDelivery.commentary` without delaying or blocking live WebSocket broadcasts.
- **Ask the Match — `POST /api/matches/{id}/ask/`**: Requires an authenticated user (`Authorization: Bearer <access_token>`). Answers factual questions strictly from stored PostgreSQL match, innings, scoreboard, and ball delivery data.

Request body:
```json
{
  "question": "What is the current score and venue?"
}
```

Response (`200 OK`):
```json
{
  "answer": "India are 4/0 after 0.1 overs at Wankhede Stadium."
}
```

Returns `400` for empty/oversized questions, `401` if unauthenticated, `404` for unknown matches, and `503` if the Gemini API is unavailable.

## Admin Match Simulation

- **Simulate Match — `POST /api/matches/{id}/simulate/`**: Requires an authenticated `admin` user (`Authorization: Bearer <access_token>`). Simulates ball-by-ball deliveries (runs, wickets, wides, no-balls) across both innings using existing delivery, scoreboard, prediction-scoring, WebSocket broadcast, and AI commentary logic. Prevents simultaneous or duplicate simulations on completed matches (`409 Conflict`).

Request body (all fields optional):
```json
{
  "overs_per_innings": 2,
  "seed": 42,
  "delay_seconds": 0.0
}
```

Response (`200 OK`):
```json
{
  "match_id": 1,
  "status": "completed",
  "overs_per_innings": 2,
  "deliveries_simulated": 25,
  "result": "Australia won by 8 wicket(s)",
  "innings": []
}
```

## Real Cricket Data (SportScore API)

Public endpoints proxying and caching SportScore responses for `60` seconds (`User-Agent: KrikbuzzLive/1.0`), using `CACHES['default']` (Redis in production, `LocMemCache` locally):

- `GET /api/matches/real/` — optional `?status=live|upcoming|completed` and `?date=YYYY-MM-DD`
- `GET /api/matches/real/<slug>/` — match summary, scorecard (when available), and provider ball-by-ball entries without fabricating missing deliveries

### Frontend (React + Vite + Tailwind CSS)

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.
