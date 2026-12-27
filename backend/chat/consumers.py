"""
WebSocket consumers for live match chat.
"""

import json

from channels.generic.websocket import AsyncWebsocketConsumer

from chat.realtime import chat_group_name


class MatchChatConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for match chat rooms (`/ws/chat/<match_id>/`)."""

    async def connect(self):
        self.match_id = self.scope['url_route']['kwargs']['match_id']
        self.room_group_name = chat_group_name(self.match_id)
        self.joined_group = False

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        self.joined_group = True
        await self.accept()

    async def disconnect(self, close_code):
        if getattr(self, 'joined_group', False) and getattr(self, 'room_group_name', None):
            await self.channel_layer.group_discard(self.room_group_name, self.channel_name)
            self.joined_group = False

    async def receive(self, text_data=None, bytes_data=None):
        if not text_data:
            return
        try:
            payload = json.loads(text_data)
        except (TypeError, ValueError):
            await self.send(
                text_data=json.dumps({
                    'type': 'error',
                    'code': 'invalid_json',
                    'detail': 'Message must be valid JSON.',
                })
            )
            return

        if not isinstance(payload, dict):
            return

        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'chat_message',
                'message': payload.get('message', ''),
            },
        )

    async def chat_message(self, event):
        if 'payload' in event:
            await self.send(text_data=json.dumps(event['payload']))
            return
        await self.send(text_data=json.dumps({'message': event['message']}))
