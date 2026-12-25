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
- Redis 7+ (or Memurai on Windows)

## Environment Setup

### 1. Backend (`backend/.env`)

Copy `backend/.env.example` to `backend/.env` and update values for your local PostgreSQL and Redis instances:

```powershell
Copy-Item backend\.env.example backend\.env
```

Key environment variables:
- `DJANGO_SECRET_KEY`
- `DJANGO_DEBUG`
- `DJANGO_ALLOWED_HOSTS`
- `CORS_ALLOWED_ORIGINS`
- `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`
- `REDIS_URL`
- `GEMINI_API_KEY` (used in a later phase)

### 2. Frontend (`frontend/.env`)

Copy `frontend/.env.example` to `frontend/.env`:

```powershell
Copy-Item frontend\.env.example frontend\.env
```

## Installation & Running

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

### Frontend (React + Vite + Tailwind CSS)

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` in your browser.
