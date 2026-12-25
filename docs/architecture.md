# Krikbuzz Live — Architecture Overview

## Overview

Krikbuzz Live is separated into an independent React SPA frontend and a Django REST + Channels backend.

- **Frontend (`frontend/`)**: React + Vite + JavaScript + Tailwind CSS + React Router.
- **Backend (`backend/`)**: Django (`config` project) + Django REST Framework + SimpleJWT + Django Channels (Daphne ASGI) + PostgreSQL + Redis.

## Backend Modules

- `accounts` — Authentication, user accounts, and SimpleJWT token endpoints (`/api/auth/`).
- `matches` — Cricket match centre, fixtures, and live scoreboard APIs (`/api/matches/`).
- `predictions` — Fan prediction polls and leaderboards (`/api/predictions/`).
- `chat` — Match chat REST APIs (`/api/chat/`) and WebSocket consumer (`ws/chat/<match_id>/`).
- `ai_services` — Gemini API match insights integration planned for a later phase (`/api/ai/`).

## Realtime & ASGI Flow

`config/asgi.py` configures `ProtocolTypeRouter`:
- `http` -> Standard Django ASGI application (`get_asgi_application()`).
- `websocket` -> `AllowedHostsOriginValidator` + `AuthMiddlewareStack` + `URLRouter` using `config/routing.py` and Redis (`channels_redis.core.RedisChannelLayer`).
