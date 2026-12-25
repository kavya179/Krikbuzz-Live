"""
WebSocket consumers for live match chat.
"""

import json

from channels.generic.websocket import AsyncWebsocketConsumer


class MatchChatConsumer(AsyncWebsocketConsumer):
    """Placeholder WebSocket consumer verifying Channels room routing."""

    async def connect(self):
        self.match_id = self.scope['url_route']['kwargs']['match_id']
        self.room_group_name = f'match_chat_{self.match_id}'

        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.room_group_name, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        if not text_data:
            return
        payload = json.loads(text_data)
        await self.channel_layer.group_send(
            self.room_group_name,
            {
                'type': 'chat_message',
                'message': payload.get('message', ''),
            },
        )

    async def chat_message(self, event):
        await self.send(text_data=json.dumps({'message': event['message']}))
