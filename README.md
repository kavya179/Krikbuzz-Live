# Krikbuzz Live

**Krikbuzz Live** is a full-stack real-time cricket match centre and fan engagement platform built for the **AccioJob India AI Open**. It combines live external cricket data (SportScore), admin-operated real-time simulated/ball-by-ball fixtures over Django Channels WebSockets, deterministic ball-by-ball and over-by-over fan prediction games, leaderboards, moderated fan chat, and grounded Google Gemini AI features.

---

## 1. Project Overview

Krikbuzz Live separates interactive **PostgreSQL + WebSocket live/simulated fixtures** (`/matches/:id`) from **external real-world cricket fixtures** fetched via SportScore (`/matches/real/:slug`), reusing shared React UI components (`ScorecardPanel`, `AskMatchPanel`) while enforcing strict data integrity—real matches never fabricate missing ball-by-ball deliveries, and prediction points are evaluated strictly on the backend against committed `BallDelivery` rows.

---

## 2. Main Features

- **JWT Role-Based Authentication**: Email signup & login using SimpleJWT (`fan` role enforced server-side on signup; `admin` role protected).
- **Live & Completed Match Centre**: Real-time scoreboard, multi-innings scorecards, computed match result/winner summaries, ball-by-ball commentary feed, and persistent WebSocket updates (`/ws?matchId=<id>&since=<seq>`) with catch-up replay and duplicate prevention.
- **External Real Cricket Integration (`SportScore`)**: Cached (60s) live matches, fixtures/results, detailed batting & bowling scorecards, 30-second live polling, `fetched_at` timestamps, and `"Powered by SportScore"` attribution.
- **Next-Ball & Over Prediction Games**:
  - 9 next-ball outcomes (`Dot ball`, `1 run`, `2 runs`, `3 runs`, `Four`, `Six`, `Wicket`, `Wide`, `No-ball`), `+10 pts` exact match, atomic locking, idempotent scoring, fan stats (`total_points`, `accuracy`), and `/leaderboard`.
  - Classic over-bucket predictions (`0-5`, `6-10`, `11+`, awarding `10`/`3`/`0` pts).
- **AI Features (Google Gemini)**:
  - Asynchronous non-blocking one-line ball commentary saved per delivery.
  - **Ask the Match** chatbot supporting Playing XI / lineups, captain/keeper/subs, batting/bowling statistics, target/chase context, analysis, and multi-turn session follow-ups.
  - **AI Match Summary** (cached per match state) with innings overview, batting/bowling performance, wickets, match situation, and 3 key highlights.
  - Fail-closed **Chat Moderation** (`HTTP 422` rejection + `5` msgs / `10s` rate limit).
- **Admin Dashboard (`/admin`)**: Create fixtures, start innings, bowl individual live deliveries (`Record Live Ball`), or run atomic full-match simulations (`POST /api/matches/:id/simulate/`).

---

## 3. Technology Stack

| Layer | Technology |
|---|---|
| **Frontend** | React 19, Vite, JavaScript, Tailwind CSS v4, React Router v7 |
| **Backend** | Python 3.13, Django 6.1, Django REST Framework, SimpleJWT, Django Channels 4, Daphne ASGI, WhiteNoise |
| **Database** | PostgreSQL |
| **Cache / Realtime** | `InMemoryChannelLayer` + `LocMemCache` (local dev) / Redis (`channels-redis` + `RedisCache` in production) |
| **AI & External Data** | Google Gemini REST API (`gemini-2.5-flash`), SportScore Cricket API (`KrikbuzzLive/1.0`) |
| **Testing & Lint** | Django `APITestCase` / `TransactionTestCase` / `ChannelsLiveServerTestCase`, Vitest, React Testing Library, `oxlint` |

---

## 4. Prerequisites

- Python `3.12+`
- Node.js `20+` and `npm`
- PostgreSQL `15+`
- Redis `7+` *(optional for local Windows development when `USE_REDIS=False`; required in production when `DJANGO_DEBUG=False`)*

---

## 5. Complete Windows Local Setup Instructions

```powershell
git clone https://github.com/kavya179/Krikbuzz-Live.git
cd Krikbuzz-Live
```

Copy environment templates (never commit `.env`):

```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```

---

## 6. PostgreSQL Database Setup

Ensure PostgreSQL is running locally on port `5432` and create the database referenced in `backend/.env`:

```sql
CREATE DATABASE krikbuzz_live;
```

Update `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, and `DB_PORT` inside `backend/.env`.

---

## 7. Backend Installation and Startup (`backend/`)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py check
python manage.py migrate
daphne -b 127.0.0.1 -p 8000 config.asgi:application
```

Verify health endpoint:
- `GET http://127.0.0.1:8000/api/health/` -> `{"status": "ok"}`

---

## 8. Frontend Installation and Startup (`frontend/`)

Open a second PowerShell terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.

---

## 9. `.env.example` Placeholder Configuration

- **`backend/.env.example`**: includes safe placeholders for `DJANGO_DEBUG`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `DB_*`, `USE_REDIS`, `REDIS_URL`, `JWT_*`, `THROTTLE_*`, `DJANGO_SECURE_*`, `GEMINI_API_KEY`, and `GEMINI_MODEL`.
- **`frontend/.env.example`**:
  ```env
  VITE_API_BASE_URL=http://127.0.0.1:8000/api
  VITE_WS_BASE_URL=ws://127.0.0.1:8000/ws
  ```

---

## 10. Required Environment Variables

| Variable | Where | Local Default | Production Requirement |
|---|---|---|---|
| `DJANGO_DEBUG` | Backend | `True` | Must be `False` (default if omitted) |
| `DJANGO_SECRET_KEY` | Backend | Transient dev key | **Required** cryptographically random key |
| `DJANGO_ALLOWED_HOSTS` | Backend | `localhost,127.0.0.1` | **Required** explicit hostnames (no `*`) |
| `CORS_ALLOWED_ORIGINS` | Backend | `http://localhost:5173,http://127.0.0.1:5173` | Deployed HTTPS frontend origin(s) |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Backend | Local Postgres (`5432`) | **Required** managed PostgreSQL credentials |
| `REDIS_URL` / `USE_REDIS` | Backend | `USE_REDIS=False` (in-memory) | **`REDIS_URL` required** when `DEBUG=False` |
| `GEMINI_API_KEY` | Backend | Optional locally (`503` if unset) | Required for AI commentary, chat moderation, Ask Match & summary |
| `VITE_API_BASE_URL` | Frontend | `http://127.0.0.1:8000/api` | Deployed HTTPS backend `/api` URL |
| `VITE_WS_BASE_URL` | Frontend | `ws://127.0.0.1:8000/ws` | Deployed `wss://.../ws` WebSocket URL |

---

## 11. Test Commands and Actual Results

Run from `backend/`:
```powershell
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py test
```
- `manage.py check`: **PASS** (`System check identified no issues (0 silenced).`)
- `manage.py makemigrations --check --dry-run`: **PASS** (`No changes detected`)
- `manage.py test`: **PASS** (`Ran 73 tests in 375.825s — OK`) *(unit/API tests mock external Gemini and SportScore HTTP calls; live SportScore and Gemini integrations were separately verified via real requests)*

Run from `frontend/`:
```powershell
npm run lint
npm test
npm run build
```
- `npm run lint` (`oxlint`): **PASS** (`Found 0 warnings and 0 errors.` across 32 files)
- `npm test` (`vitest run`): **PASS** (`Test Files 6 passed (6)`, `Tests 31 passed (31)`)
- `npm run build` (`vite build`): **PASS** (`45 modules transformed`, built cleanly to `dist/`)

---

## 12. Test User Accounts

No hard-coded demo accounts or passwords are shipped in code or documentation. Create test accounts locally:
- **Fan user**: Register through the UI (`/signup`) or `POST /api/auth/signup/` (always receives `fan` role).
- **Admin user**: Run `.\.venv\Scripts\python.exe manage.py createsuperuser` inside `backend/` to access `/admin` match management and live simulation controls.

---

## 13. Feature Implementation Status

| Feature | Status | Notes |
|---|---|---|
| Email Signup / Login / SimpleJWT Auth & Role Guards | Implemented & Tested | Fan role forced on signup; admin protected |
| Live & Completed Match Scoreboard + Replay API | Implemented & Tested | PostgreSQL `Match`, `Innings`, `BallDelivery` + global `match_sequence` |
| WebSocket Live Score Updates (`/ws?matchId=<id>&since=<seq>`) | Implemented & Tested | Replay before live events; `transaction.on_commit` broadcast |
| Next-Ball Prediction (9 choices) & Over Predictions | Implemented & Tested | `+10` exact / `0` miss, atomic locking, leaderboard ranking |
| Global & Match Leaderboards (`/leaderboard`) | Implemented & Tested | HTTP `200` with empty list when no scores exist |
| Moderated Match Chat (`/api/matches/<id>/chat/` & `/ws/chat/<id>/`) | Implemented & Tested | 5 msg / 10s rate limit; fail-closed Gemini HTTP `422` rejection |
| Gemini Commentary, Ask the Match & AI Summary | Implemented & Tested | Tested mocked in `manage.py test` + live Gemini verified separately |
| SportScore Live/Fixtures/Detail Proxy (60s Cache) | Implemented & Tested | Tested mocked in `manage.py test` + live SportScore verified separately |
| Completed Match Parity (`ScorecardPanel`, History, Ask AI) | Implemented & Tested | Submissions closed with clear message; history & AI retained |

---

## 14. AI Usage Log

| Feature | Gemini Used? | Exact Purpose & Guardrails |
|---|---|---|
| Live Ball Commentary | Yes | One-line sentence (`<= 25` words) asynchronously generated from recorded delivery & scoreboard JSON only |
| Fan Chat Moderation | Yes | Fail-closed safety classification before PostgreSQL persistence (`422` unsafe, `503` unavailable) |
| Ask the Match (`POST .../ask/`) | Yes | Answers fan questions (Playing XI, batting, bowling, score, analysis, follow-ups) strictly from stored/provider match JSON |
| AI Match Summary (`.../summary/`) | Yes | Generates overview, batting/bowling performance, wickets, situation, and 3 highlights, cached by `(match_id, latest_seq, status)` |
| Prediction Scoring & Leaderboard | **No** | Strictly deterministic Django ORM comparison (`classify_delivery_outcome`) inside DB transactions |
| Score Calculations & Legal Overs | **No** | Deterministic backend aggregation (`legal_balls // 6 . legal_balls % 6`) |

---

## 15. Known Limitations & Deployment Notes

- **SportScore External Ball-by-Ball Coverage**: Free-tier SportScore fixtures frequently omit `cricket_commentary` (`null`) and `lineups` (`null`). When missing, Krikbuzz Live displays real aggregate scores/scorecards honestly, reports unavailability in Ask the Match without inventing players, and disables external next-ball predictions rather than fabricating deliveries.
- **Admin-Operated Live Fixtures**: Interactive local matches (`/matches/:id`) update when an admin records individual deliveries (`Record Live Ball` in `/admin`) or runs `Simulate Match`.
- **Daphne Development Reloading**: `daphne` does not auto-reload Python modules on file edits; restart the backend process after editing Django code.
- **Deployment Readiness**: Production config (`backend/config/settings.py`, `backend/Procfile`, `frontend/vercel.json`, WhiteNoise static storage, HTTPS/HSTS headers, Redis channel/cache config) is implemented and verified fail-safe locally, **not yet deployed to a public cloud host** (no public URL active until hosted with production PostgreSQL & Redis).

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for system diagrams, ER schema, WebSocket/REST architecture, and scoring workflows.
