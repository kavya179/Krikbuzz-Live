"""
Isolated automated tests for Phase 4 real-time match WebSockets and chat route preservation.
Uses InMemoryChannelLayer so tests run independently of a live Redis server.
"""

from datetime import timedelta
import json

from channels.db import database_sync_to_async
from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.db import connections, transaction
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from config.asgi import application
from matches.models import BallDelivery, Innings, Match
from matches.realtime import broadcast_ball_event, build_ball_event_payload

User = get_user_model()

IN_MEMORY_CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels.layers.InMemoryChannelLayer',
    },
}


@override_settings(CHANNEL_LAYERS=IN_MEMORY_CHANNEL_LAYERS, GEMINI_API_KEY='')
class LiveMatchWebSocketTests(TransactionTestCase):
    """Tests for `/ws?matchId=<id>&since=<seq>` and existing `/ws/chat/<id>/`."""

    def setUp(self):
        self.api_client = APIClient()
        self.admin_user = User.objects.create_superuser(
            email='ws-admin@krikbuzz.live',
            name='WS Admin',
            password='CricketAdmin#2026',
        )
        self.admin_token = str(RefreshToken.for_user(self.admin_user).access_token)
        self.api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.admin_token}')

        self.match = Match.objects.create(
            team_a='India',
            team_b='Australia',
            status=Match.Status.LIVE,
            venue='MCG',
            start_time=timezone.now() + timedelta(hours=1),
        )
        self.innings1 = Innings.objects.create(
            match=self.match,
            batting_team='India',
            bowling_team='Australia',
            innings_number=1,
        )
        self.match.current_innings = self.innings1
        self.match.save(update_fields=['current_innings'])

    async def asyncTearDown(self):
        await database_sync_to_async(connections.close_all)()
        await super().asyncTearDown()

    def _ws_communicator(self, path, origin=b'http://localhost:5173'):
        headers = [(b'origin', origin)] if origin else []
        return WebsocketCommunicator(application, path, headers=headers)

    def _record_ball_sync(self, payload):
        url = reverse('match-balls', kwargs={'match_id': self.match.id})
        return self.api_client.post(url, payload, format='json')

    def _create_innings_sync(self, payload):
        url = reverse('match-innings-create', kwargs={'match_id': self.match.id})
        return self.api_client.post(url, payload, format='json')

    async def test_ws_connect_public_ping_and_structured_errors(self):
        communicator = self._ws_communicator(
            f'/ws?matchId={self.match.id}&since=0',
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)

        # Ping works
        await communicator.send_json_to({'type': 'ping'})
        self.assertEqual(await communicator.receive_json_from(), {'type': 'pong'})

        # Invalid JSON returns structured error without crashing consumer
        await communicator.send_to(text_data='not-valid-json')
        err_json = await communicator.receive_json_from()
        self.assertEqual(err_json['type'], 'error')
        self.assertEqual(err_json['code'], 'invalid_json')

        # Write attempt rejected with structured error
        await communicator.send_json_to({'type': 'record_ball', 'runs': 6})
        err_write = await communicator.receive_json_from()
        self.assertEqual(err_write['type'], 'error')
        self.assertEqual(err_write['code'], 'forbidden_action')

        # Consumer remains alive after errors
        await communicator.send_json_to({'type': 'ping'})
        self.assertEqual(await communicator.receive_json_from(), {'type': 'pong'})

        await communicator.disconnect()

    async def test_ws_rejects_invalid_match_and_invalid_since(self):
        invalid_paths = [
            '/ws',
            '/ws?matchId=abc&since=0',
            '/ws?matchId=0&since=0',
            '/ws?matchId=999999&since=0',
            f'/ws?matchId={self.match.id}&since=-1',
            f'/ws?matchId={self.match.id}&since=notanint',
        ]
        for path in invalid_paths:
            communicator = self._ws_communicator(path)
            connected, close_code = await communicator.connect()
            self.assertFalse(connected, msg=f'Expected rejection for {path}')
            self.assertIn(close_code, (4400, 4404))

    async def test_ws_broadcasts_committed_balls_to_multiple_clients_across_innings(self):
        c1 = self._ws_communicator(f'/ws?matchId={self.match.id}&since=0')
        c2 = self._ws_communicator(f'/ws?matchId={self.match.id}&since=0')
        self.assertTrue((await c1.connect())[0])
        self.assertTrue((await c2.connect())[0])

        # Ball 1 in Innings 1
        res1 = await database_sync_to_async(self._record_ball_sync)(
            {'runs': 4, 'commentary': 'Four through covers'}
        )
        self.assertEqual(res1.status_code, status.HTTP_201_CREATED)

        # Ball 2 in Innings 1
        res2 = await database_sync_to_async(self._record_ball_sync)(
            {'runs': 1, 'extra_type': 'wide', 'extras': 1, 'commentary': 'Wide ball'}
        )
        self.assertEqual(res2.status_code, status.HTTP_201_CREATED)

        # Start Innings 2 and record Ball 1 of Innings 2 (seq must continue globally as 3)
        res_inn2 = await database_sync_to_async(self._create_innings_sync)(
            {'batting_team': 'Australia', 'bowling_team': 'India', 'innings_number': 2}
        )
        self.assertEqual(res_inn2.status_code, status.HTTP_201_CREATED)

        res3 = await database_sync_to_async(self._record_ball_sync)(
            {'runs': 6, 'commentary': 'Maximum over long-on'}
        )
        self.assertEqual(res3.status_code, status.HTTP_201_CREATED)

        for client in (c1, c2):
            ev1 = await client.receive_json_from()
            ev2 = await client.receive_json_from()
            ev3 = await client.receive_json_from()

            self.assertEqual(ev1['type'], 'ball')
            self.assertEqual(ev1['seq'], 1)
            self.assertEqual(ev1['delivery']['sequence_number'], 1)
            self.assertEqual(ev1['scoreboard']['total_runs'], 4)
            self.assertEqual(ev1['scoreboard']['overs'], '0.1')

            self.assertEqual(ev2['type'], 'ball')
            self.assertEqual(ev2['seq'], 2)
            self.assertEqual(ev2['delivery']['sequence_number'], 2)
            self.assertEqual(ev2['scoreboard']['total_runs'], 6)
            self.assertEqual(ev2['scoreboard']['overs'], '0.1')

            self.assertEqual(ev3['type'], 'ball')
            self.assertEqual(ev3['seq'], 3)
            self.assertEqual(ev3['delivery']['innings_number'], 2)
            self.assertEqual(ev3['delivery']['sequence_number'], 1)
            self.assertEqual(ev3['scoreboard']['innings_number'], 2)
            self.assertEqual(ev3['scoreboard']['batting_team'], 'Australia')
            self.assertEqual(ev3['scoreboard']['total_runs'], 6)
            self.assertEqual(ev3['scoreboard']['overs'], '0.1')

        await c1.disconnect()
        await c2.disconnect()

    async def test_ws_does_not_broadcast_if_transaction_rolls_back(self):
        communicator = self._ws_communicator(
            f'/ws?matchId={self.match.id}&since=0',
        )
        self.assertTrue((await communicator.connect())[0])

        def rolled_back_save():
            with self.assertRaises(RuntimeError):
                with transaction.atomic():
                    delivery = BallDelivery.objects.create(
                        match=self.match,
                        innings=self.innings1,
                        sequence_number=1,
                        match_sequence=1,
                        over_number=0,
                        ball_number=1,
                        runs=4,
                    )
                    payload = build_ball_event_payload(delivery, self.match, self.innings1)
                    transaction.on_commit(
                        lambda: broadcast_ball_event(self.match.id, payload)
                    )
                    raise RuntimeError('Simulated DB rollback')

        await database_sync_to_async(rolled_back_save)()
        self.assertTrue(await communicator.receive_nothing())
        await communicator.disconnect()

    async def test_ws_reconnect_replays_missed_balls_in_order_without_duplicates(self):
        # Record 3 balls before client reconnects
        for runs in (1, 4, 2):
            res = await database_sync_to_async(self._record_ball_sync)({'runs': runs})
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # Start Innings 2 and record 1 more ball (global seq = 4)
        await database_sync_to_async(self._create_innings_sync)(
            {'batting_team': 'Australia', 'bowling_team': 'India', 'innings_number': 2}
        )
        res4 = await database_sync_to_async(self._record_ball_sync)({'runs': 6})
        self.assertEqual(res4.status_code, status.HTTP_201_CREATED)

        # Client reconnects after seq=2 -> must receive seq=3 and seq=4 in ascending order
        communicator = self._ws_communicator(
            f'/ws?matchId={self.match.id}&since=2',
        )
        self.assertTrue((await communicator.connect())[0])

        replay_3 = await communicator.receive_json_from()
        replay_4 = await communicator.receive_json_from()
        self.assertEqual([replay_3['seq'], replay_4['seq']], [3, 4])
        self.assertEqual(replay_3['delivery']['innings_number'], 1)
        self.assertEqual(replay_4['delivery']['innings_number'], 2)

        # Duplicate broadcast with seq <= 4 must be ignored by consumer deduplication
        await database_sync_to_async(broadcast_ball_event)(self.match.id, replay_4)
        self.assertTrue(await communicator.receive_nothing())

        # New live ball (seq=5) arrives cleanly after replay
        res5 = await database_sync_to_async(self._record_ball_sync)({'runs': 0})
        self.assertEqual(res5.status_code, status.HTTP_201_CREATED)
        live_5 = await communicator.receive_json_from()
        self.assertEqual(live_5['seq'], 5)
        self.assertEqual(live_5['type'], 'ball')

        await communicator.disconnect()

    async def test_ws_live_event_arriving_during_buffer_drain_preserves_strict_order(self):
        from matches.consumers import LiveMatchConsumer

        # Seed DB with seq=1 and seq=2
        for runs in (1, 4):
            res = await database_sync_to_async(self._record_ball_sync)({'runs': runs})
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        def make_event(seq_num):
            return {
                'type': 'ball',
                'seq': seq_num,
                'delivery': {'id': seq_num, 'sequence_number': seq_num},
                'scoreboard': {'match_id': self.match.id, 'total_runs': seq_num},
            }

        consumer = LiveMatchConsumer()
        consumer.scope = {
            'type': 'websocket',
            'query_string': f'matchId={self.match.id}&since=0'.encode(),
        }
        consumer.channel_layer = get_channel_layer()
        consumer.channel_name = 'test-replay-drain-channel'

        sent_messages = []

        async def mock_accept():
            return None

        async def mock_send(text_data=None, bytes_data=None):
            payload = json.loads(text_data)
            sent_messages.append(payload)

            # Yield once during send so concurrent tasks can interleave
            if payload['seq'] == 1:
                # Duplicate overlap (seq=2) plus buffered live events (seq=3, seq=4) arrive mid-replay
                await consumer.match_ball({'payload': make_event(2)})
                await consumer.match_ball({'payload': make_event(3)})
                await consumer.match_ball({'payload': make_event(4)})
            elif payload['seq'] == 3:
                # Live event seq=5 arrives WHILE buffer [3, 4] is being drained
                self.assertTrue(consumer.replay_in_progress)
                await consumer.match_ball({'payload': make_event(5)})

        consumer.accept = mock_accept
        consumer.send = mock_send

        await consumer.connect()

        self.assertFalse(consumer.replay_in_progress)
        self.assertEqual(consumer.buffered_live_events, [])
        self.assertEqual([m['seq'] for m in sent_messages], [1, 2, 3, 4, 5])

        # Subsequent live event seq=6 streams directly without duplicates
        await consumer.match_ball({'payload': make_event(5)})
        await consumer.match_ball({'payload': make_event(6)})
        self.assertEqual([m['seq'] for m in sent_messages], [1, 2, 3, 4, 5, 6])

        await consumer.disconnect(1000)

    async def test_existing_chat_websocket_route_still_works(self):
        # Anonymous connection is rejected
        anon_comm = self._ws_communicator(f'/ws/chat/{self.match.id}/')
        connected, close_code = await anon_comm.connect()
        self.assertFalse(connected)
        self.assertEqual(close_code, 4401)

        # Authenticated connection works for receiving, rejects direct WS writes
        chat_comm = self._ws_communicator(
            f'/ws/chat/{self.match.id}/?token={self.admin_token}',
        )
        connected, _ = await chat_comm.connect()
        self.assertTrue(connected)

        await chat_comm.send_json_to({'type': 'ping'})
        self.assertEqual(await chat_comm.receive_json_from(), {'type': 'pong'})

        await chat_comm.send_json_to({'message': 'Go India!'})
        forbidden = await chat_comm.receive_json_from()
        self.assertEqual(forbidden['type'], 'error')
        self.assertEqual(forbidden['code'], 'forbidden_action')

        await chat_comm.send_to(text_data='{bad json')
        err = json.loads(await chat_comm.receive_from())
        self.assertEqual(err['code'], 'invalid_json')

        await chat_comm.disconnect()

    async def test_rest_and_websocket_multi_innings_replay_consistency(self):
        # Record 2 balls in innings 1 (seq 1..2, match_sequence 1..2)
        for runs in (1, 4):
            res = await database_sync_to_async(self._record_ball_sync)({'runs': runs})
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # Create innings 2 and record 2 balls (seq 1..2, match_sequence 3..4)
        inn2_res = await database_sync_to_async(self._create_innings_sync)({
            'innings_number': 2,
            'batting_team': 'Australia',
            'bowling_team': 'India',
        })
        self.assertEqual(inn2_res.status_code, status.HTTP_201_CREATED)
        for runs in (2, 6):
            res = await database_sync_to_async(self._record_ball_sync)({'runs': runs})
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # REST replay from since=2
        balls_url = reverse('match-balls', kwargs={'match_id': self.match.id})
        rest_client = APIClient()
        rest_res = await database_sync_to_async(rest_client.get)(f'{balls_url}?since=2')
        self.assertEqual(rest_res.status_code, status.HTTP_200_OK)
        rest_seqs = [b['match_sequence'] for b in rest_res.data]

        # WebSocket replay from since=2
        ws_comm = self._ws_communicator(f'/ws?matchId={self.match.id}&since=2')
        self.assertTrue((await ws_comm.connect())[0])
        ws_events = [await ws_comm.receive_json_from(), await ws_comm.receive_json_from()]
        self.assertTrue(await ws_comm.receive_nothing())

        ws_seqs = [ev['seq'] for ev in ws_events]
        ws_delivery_seqs = [ev['delivery']['match_sequence'] for ev in ws_events]

        self.assertEqual(rest_seqs, [3, 4])
        self.assertEqual(ws_seqs, rest_seqs)
        self.assertEqual(ws_delivery_seqs, rest_seqs)

        await ws_comm.disconnect()
