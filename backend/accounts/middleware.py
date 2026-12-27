"""
Channels ASGI middleware for authenticating WebSocket connections via SimpleJWT.
"""

from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import AccessToken


def _extract_bearer_token(scope) -> str | None:
    """Extract JWT access token from Authorization header or `?token=` query parameter."""
    headers = dict(scope.get('headers') or [])
    auth_header = headers.get(b'authorization')
    if auth_header:
        decoded = auth_header.decode('utf-8', errors='replace').strip()
        if decoded.lower().startswith('bearer '):
            token = decoded[7:].strip()
            if token:
                return token

    raw_query = (scope.get('query_string') or b'').decode('utf-8', errors='replace')
    params = parse_qs(raw_query, keep_blank_values=False)
    token_values = params.get('token')
    if token_values and token_values[0].strip():
        return token_values[0].strip()

    return None


@database_sync_to_async
def _get_user_from_jwt(raw_token: str):
    User = get_user_model()
    try:
        validated = AccessToken(raw_token)
        user_id = validated.get('user_id')
        if user_id is None:
            return AnonymousUser()
        user = User.objects.filter(pk=user_id, is_active=True).first()
        return user if user is not None else AnonymousUser()
    except (TokenError, InvalidToken, ValueError, TypeError):
        return AnonymousUser()


class JwtAuthMiddleware:
    """Populate `scope['user']` from SimpleJWT access token when present on WebSocket connections."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        token = _extract_bearer_token(scope)
        if token is not None:
            scope = dict(scope)
            scope['user'] = await _get_user_from_jwt(token)
        elif 'user' not in scope:
            scope = dict(scope)
            scope['user'] = AnonymousUser()
        return await self.inner(scope, receive, send)
