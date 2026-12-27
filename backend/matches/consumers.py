"""
WebSocket consumers for real-time live match scoreboard and ball-by-ball updates.
"""

import json
from urllib.parse import parse_qs

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from matches.models import BallDelivery, Match
from matches.realtime import build_ball_event_payload, match_group_name


class LiveMatchConsumer(AsyncWebsocketConsumer):
    """
    Read-only WebSocket stream for a single match: `/ws?matchId=<id>&since=<seq>`.

    - Publicly readable for any valid match.
    - Replays missed deliveries (`match_sequence > since`) in ascending order.
    - Buffers live broadcasts during replay to prevent gaps or duplicate events.
    - Rejects client write operations with structured JSON errors.
    """

    async def connect(self):
        self.joined_group = False
        self.room_group_name = None
        self.match_id = None
        self.replay_in_progress = True
        self.buffered_live_events = []
        self.buffered_status_events = []
        self.buffered_commentary_events = []
        self.last_sent_seq = 0
        self.last_broadcast_status = None

        raw_query = self.scope.get('query_string', b'').decode('utf-8', errors='replace')
        params = parse_qs(raw_query, keep_blank_values=True)

        match_id_values = params.get('matchId')
        if not match_id_values or not match_id_values[0].strip():
            await self.close(code=4400)
            return

        try:
            match_id = int(match_id_values[0])
        except ValueError:
            await self.close(code=4400)
            return

        if match_id <= 0:
            await self.close(code=4400)
            return

        since_values = params.get('since')
        if since_values and since_values[0].strip() != '':
            try:
                since = int(since_values[0])
            except ValueError:
                await self.close(code=4400)
                return
            if since < 0:
                await self.close(code=4400)
                return
        else:
            since = 0

        match_exists = await self._match_exists(match_id)
        if not match_exists:
            await self.close(code=4404)
            return

        self.match_id = match_id
        self.last_sent_seq = since
        self.room_group_name = match_group_name(match_id)

        # Subscribe to the match group before querying replay rows so no live events are missed.
        await self.channel_layer.group_add(self.room_group_name, self.channel_name)
        self.joined_group = True
        await self.accept()

        missed_events = await self._get_missed_ball_events(match_id, since)
        for event_payload in missed_events:
            seq = event_payload['seq']
            if seq > self.last_sent_seq:
                await self.send(text_data=json.dumps(event_payload))
                self.last_sent_seq = seq

        while (
            self.buffered_live_events
            or self.buffered_status_events
            or self.buffered_commentary_events
        ):
            if self.buffered_live_events:
                pending = sorted(self.buffered_live_events, key=lambda item: item['seq'])
                self.buffered_live_events.clear()
                for event_payload in pending:
                    seq = event_payload['seq']
                    if seq > self.last_sent_seq:
                        await self.send(text_data=json.dumps(event_payload))
                        self.last_sent_seq = seq
            if self.buffered_commentary_events:
                pending_commentary = list(self.buffered_commentary_events)
                self.buffered_commentary_events.clear()
                for comm_payload in pending_commentary:
                    await self.send(text_data=json.dumps(comm_payload))
            if self.buffered_status_events:
                pending_statuses = list(self.buffered_status_events)
                self.buffered_status_events.clear()
                for status_payload in pending_statuses:
                    await self._emit_match_status(status_payload)

        self.replay_in_progress = False

    async def disconnect(self, close_code):
        if self.joined_group and self.room_group_name:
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

        msg_type = payload.get('type')
        if msg_type == 'ping':
            await self.send(text_data=json.dumps({'type': 'pong'}))
            return

        await self._send_error(
            code='forbidden_action',
            detail='This WebSocket is read-only. Write operations are not permitted.',
        )

    async def match_ball(self, event):
        """Handle live ball broadcasts from the channel layer."""
        payload = event.get('payload')
        if not isinstance(payload, dict) or 'seq' not in payload:
            return

        if self.replay_in_progress:
            self.buffered_live_events.append(payload)
            return

        seq = payload['seq']
        if seq <= self.last_sent_seq:
            return

        self.last_sent_seq = seq
        await self.send(text_data=json.dumps(payload))

    async def match_status(self, event):
        """Handle committed match status broadcasts (e.g. completed) from the channel layer."""
        payload = event.get('payload')
        if not isinstance(payload, dict) or 'status' not in payload:
            return

        if getattr(self, 'replay_in_progress', False):
            if not hasattr(self, 'buffered_status_events'):
                self.buffered_status_events = []
            self.buffered_status_events.append(payload)
            return

        await self._emit_match_status(payload)

    async def _emit_match_status(self, payload: dict):
        next_status = payload.get('status')
        if (
            next_status == Match.Status.COMPLETED
            and getattr(self, 'last_broadcast_status', None) == Match.Status.COMPLETED
        ):
            return
        self.last_broadcast_status = next_status
        await self.send(text_data=json.dumps(payload))

    async def match_commentary(self, event):
        """Handle asynchronous AI ball commentary updates from the channel layer."""
        payload = event.get('payload')
        if not isinstance(payload, dict) or 'delivery_id' not in payload:
            return

        if getattr(self, 'replay_in_progress', False):
            if not hasattr(self, 'buffered_commentary_events'):
                self.buffered_commentary_events = []
            self.buffered_commentary_events.append(payload)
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

    @database_sync_to_async
    def _get_missed_ball_events(self, match_id: int, since: int) -> list[dict]:
        deliveries = (
            BallDelivery.objects.select_related('innings', 'match')
            .filter(match_id=match_id, match_sequence__gt=since)
            .order_by('match_sequence', 'id')
        )
        return [build_ball_event_payload(delivery) for delivery in deliveries]
