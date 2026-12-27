"""
WebSocket consumers for live match chat.
"""

import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from accounts.models import User
from chat.realtime import chat_group_name
from matches.models import Match


class MatchChatConsumer(AsyncWebsocketConsumer):
    """
    Authenticated, broadcast-only WebSocket consumer for match chat rooms (`/ws/chat/<match_id>/`).

    - Requires an authenticated, active fan or admin user.
    - Validates `match_id` is a positive integer referencing an existing `Match`.
    - Rejects direct client message publishing so all writes go through the rate-limited,
      Gemini-moderated REST endpoint (`POST /api/matches/<match_id>/chat/`).
    """

    async def connect(self):
        self.joined_group = False
        self.room_group_name = None
        self.match_id = None

        user = self.scope.get('user')
        if not user or not getattr(user, 'is_authenticated', False):
            await self.close(code=4401)
            return

        if not getattr(user, 'is_active', False) or getattr(user, 'role', None) not in (
            User.Role.FAN,
            User.Role.ADMIN,
        ):
            await self.close(code=4403)
            return

        raw_match_id = self.scope.get('url_route', {}).get('kwargs', {}).get('match_id')
        try:
            match_id = int(raw_match_id)
        except (TypeError, ValueError):
            await self.close(code=4400)
            return

        if match_id <= 0 or not await self._match_exists(match_id):
            await self.close(code=4404 if match_id > 0 else 4400)
            return

        self.match_id = match_id
        self.room_group_name = chat_group_name(self.match_id)

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        self.joined_group = True
        await self.accept()

    async def disconnect(self, close_code):
        if getattr(self, 'joined_group', False) and getattr(self, 'room_group_name', None):
            await self.channel_layer.group_discard(self.room_group_name, self.channel_name)
            self.joined_group = False

    async def receive(self, text_data=None, bytes_data=None):
        if text_data is None:
            await self._send_error(
                code='invalid_payload',
                detail='Only UTF-8 JSON text messages are supported.',
            )
            return

        try:
            payload = json.loads(text_data)
        except (TypeError, ValueError):
            await self._send_error(
                code='invalid_json',
                detail='Message must be valid JSON.',
            )
            return

        if not isinstance(payload, dict):
            await self._send_error(
                code='invalid_payload',
                detail='Message payload must be a JSON object.',
            )
            return

        if payload.get('type') == 'ping':
            await self.send(text_data=json.dumps({'type': 'pong'}))
            return

        await self._send_error(
            code='forbidden_action',
            detail='Direct WebSocket chat publishing is not allowed. Send messages via POST /api/matches/<match_id>/chat/.',
        )

    async def chat_message(self, event):
        payload = event.get('payload')
        if not isinstance(payload, dict):
            return
        await self.send(text_data=json.dumps(payload))

    async def _send_error(self, code: str, detail: str):
        await self.send(
            text_data=json.dumps({
                'type': 'error',
                'code': code,
                'detail': detail,
            })
        )

    @database_sync_to_async
    def _match_exists(self, match_id: int) -> bool:
        return Match.objects.filter(pk=match_id).exists()
