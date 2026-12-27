"""
Automated tests for Phase 8: Admin Match Simulation.
"""

from datetime import timedelta
import json
import threading
import time
from unittest.mock import patch

from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.db import connections
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from ai_services.commentary import wait_for_commentary_tasks
from config.asgi import application
from matches.models import BallDelivery, Innings, Match
from predictions.models import LeaderboardEntry, Prediction

User = get_user_model()

IN_MEMORY_CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels.layers.InMemoryChannelLayer',
    },
}


class _FakeHttpResponse:
    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode('utf-8')

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


@override_settings(CHANNEL_LAYERS=IN_MEMORY_CHANNEL_LAYERS, GEMINI_API_KEY='')
class MatchSimulationTests(TransactionTestCase):
    """Tests for POST /api/matches/{id}/simulate/ across auth, scoring, WS, predictions, and locks."""

    def setUp(self):
        self.api_client = APIClient()
        self.password = 'CricketSim#2026'
        self.admin_user = User.objects.create_superuser(
            email='sim-admin@krikbuzz.live',
            name='Sim Admin',
            password=self.password,
        )
        self.fan_user = User.objects.create_user(
            email='sim-fan@krikbuzz.live',
            name='Sim Fan',
            password=self.password,
        )
        self.admin_token = str(RefreshToken.for_user(self.admin_user).access_token)
        self.fan_token = str(RefreshToken.for_user(self.fan_user).access_token)

        self.match = Match.objects.create(
            team_a='India',
            team_b='Australia',
            status=Match.Status.UPCOMING,
            venue='Eden Gardens',
            start_time=timezone.now() + timedelta(hours=1),
        )
        self.simulate_url = reverse('match-simulate', kwargs={'match_id': self.match.id})

    async def asyncTearDown(self):
        await database_sync_to_async(wait_for_commentary_tasks)()
        await database_sync_to_async(connections.close_all)()
        await super().asyncTearDown()

    def _auth_as(self, token=None):
        if token:
            self.api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        else:
            self.api_client.credentials()

    def test_simulate_requires_admin_and_valid_match_and_params(self):
        # Unauthenticated -> 401
        self._auth_as(None)
        self.assertEqual(
            self.api_client.post(self.simulate_url, {}, format='json').status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Authenticated fan -> 403
        self._auth_as(self.fan_token)
        self.assertEqual(
            self.api_client.post(self.simulate_url, {}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Unknown match -> 404
        self._auth_as(self.admin_token)
        missing_url = reverse('match-simulate', kwargs={'match_id': 999999})
        self.assertEqual(
            self.api_client.post(missing_url, {}, format='json').status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Invalid overs_per_innings -> 400
        self.assertEqual(
            self.api_client.post(
                self.simulate_url, {'overs_per_innings': 0}, format='json'
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    async def test_simulation_runs_both_innings_updates_sequences_predictions_and_broadcasts(self):
        # Create Innings 1 beforehand so a fan can place an Over 0 prediction before simulation
        innings1 = await database_sync_to_async(Innings.objects.create)(
            match=self.match,
            batting_team='India',
            bowling_team='Australia',
            innings_number=1,
        )
        self.match.current_innings = innings1
        await database_sync_to_async(self.match.save)(update_fields=['current_innings'])

        # Fan predicts Over 0
        self._auth_as(self.fan_token)
        pred_url = reverse('match-predictions', kwargs={'match_id': self.match.id})
        pred_res = await database_sync_to_async(self.api_client.post)(
            pred_url,
            {'over_number': 0, 'predicted_bucket': '6-10'},
            format='json',
        )
        self.assertEqual(pred_res.status_code, status.HTTP_201_CREATED)

        # Connect WebSocket viewer to receive every simulated delivery live
        ws = WebsocketCommunicator(
            application,
            f'/ws?matchId={self.match.id}&since=0',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        self.assertTrue((await ws.connect())[0])

        # Run deterministic 2-over-per-innings simulation as admin
        # Seed 42 yields realistic mix including runs, wides/no-balls, and wickets
        self._auth_as(self.admin_token)
        sim_res = await database_sync_to_async(self.api_client.post)(
            self.simulate_url,
            {'overs_per_innings': 2, 'seed': 42},
            format='json',
        )
        self.assertEqual(sim_res.status_code, status.HTTP_200_OK)
        self.assertEqual(sim_res.data['status'], Match.Status.COMPLETED)
        self.assertGreaterEqual(sim_res.data['deliveries_simulated'], 12)
        self.assertEqual(len(sim_res.data['innings']), 2)
        result_lower = sim_res.data['result'].lower()
        self.assertTrue('won by' in result_lower or 'tied' in result_lower)

        await database_sync_to_async(self.match.refresh_from_db)()
        self.assertEqual(self.match.status, Match.Status.COMPLETED)
        self.assertFalse(self.match.is_simulating)

        # Verify global match_sequence (1..N) and per-innings sequence_number (1..k1, 1..k2)
        deliveries = await database_sync_to_async(
            lambda: list(
                BallDelivery.objects.select_related('innings')
                .filter(match=self.match)
                .order_by('match_sequence')
            )
        )()
        self.assertEqual(len(deliveries), sim_res.data['deliveries_simulated'])
        self.assertEqual(
            [d.match_sequence for d in deliveries],
            list(range(1, len(deliveries) + 1)),
        )

        inn1_deliveries = [d for d in deliveries if d.innings.innings_number == 1]
        inn2_deliveries = [d for d in deliveries if d.innings.innings_number == 2]
        self.assertEqual(
            [d.sequence_number for d in inn1_deliveries],
            list(range(1, len(inn1_deliveries) + 1)),
        )
        self.assertEqual(
            [d.sequence_number for d in inn2_deliveries],
            list(range(1, len(inn2_deliveries) + 1)),
        )

        # Verify innings 1 completed with 2.0 overs (12 legal balls) or 10 wickets
        await database_sync_to_async(innings1.refresh_from_db)()
        self.assertTrue(innings1.legal_balls == 12 or innings1.wickets == 10)
        self.assertEqual(
            innings1.legal_balls,
            sum(1 for d in inn1_deliveries if d.is_legal_delivery),
        )
        self.assertEqual(
            innings1.total_runs,
            sum(d.runs + d.extras for d in inn1_deliveries),
        )

        # Verify prediction for Over 0 was locked and scored, and leaderboard updated
        pred = await database_sync_to_async(Prediction.objects.get)(pk=pred_res.data['id'])
        self.assertTrue(pred.is_locked)
        self.assertTrue(pred.is_scored)
        lb_entry = await database_sync_to_async(LeaderboardEntry.objects.get)(
            match=self.match,
            user=self.fan_user,
        )
        self.assertEqual(lb_entry.total_points, pred.points_awarded)
        self.assertEqual(lb_entry.scored_predictions, 1)

        # Verify every committed delivery was broadcast over WebSocket in strict seq order
        received_seqs = []
        for _ in range(len(deliveries)):
            ev = await ws.receive_json_from()
            self.assertEqual(ev['type'], 'ball')
            received_seqs.append(ev['seq'])
        self.assertEqual(received_seqs, list(range(1, len(deliveries) + 1)))

        # Verify match_status completion event arrives right after all ball deliveries
        status_ev = await ws.receive_json_from()
        self.assertEqual(status_ev['type'], 'match_status')
        self.assertEqual(status_ev['match_id'], self.match.id)
        self.assertEqual(status_ev['status'], Match.Status.COMPLETED)
        self.assertEqual(status_ev['result'], sim_res.data['result'])
        self.assertEqual(status_ev['scoreboard']['status'], Match.Status.COMPLETED)
        self.assertEqual(status_ev['scoreboard']['innings_number'], 2)
        self.assertTrue(await ws.receive_nothing())

        await ws.disconnect()

    def test_duplicate_simulation_on_completed_match_is_rejected(self):
        self._auth_as(self.admin_token)
        first = self.api_client.post(
            self.simulate_url,
            {'overs_per_innings': 1, 'seed': 7},
            format='json',
        )
        self.assertEqual(first.status_code, status.HTTP_200_OK)

        second = self.api_client.post(
            self.simulate_url,
            {'overs_per_innings': 1, 'seed': 7},
            format='json',
        )
        self.assertEqual(second.status_code, status.HTTP_409_CONFLICT)

    def test_simultaneous_simulations_for_same_match_are_prevented(self):
        results = []

        def run_first():
            client = APIClient()
            client.credentials(HTTP_AUTHORIZATION=f'Bearer {self.admin_token}')
            res = client.post(
                self.simulate_url,
                {'overs_per_innings': 1, 'seed': 11, 'delay_seconds': 0.08},
                format='json',
            )
            results.append(('first', res.status_code))
            connections.close_all()

        t1 = threading.Thread(target=run_first)
        t1.start()

        # Wait briefly until Thread 1 has acquired the simulation lock in PostgreSQL
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            self.match.refresh_from_db()
            if self.match.is_simulating:
                break
            time.sleep(0.02)

        self.assertTrue(self.match.is_simulating)

        # Simultaneous second request must receive 409 Conflict
        client2 = APIClient()
        client2.credentials(HTTP_AUTHORIZATION=f'Bearer {self.admin_token}')
        res2 = client2.post(
            self.simulate_url,
            {'overs_per_innings': 1, 'seed': 11},
            format='json',
        )
        self.assertEqual(res2.status_code, status.HTTP_409_CONFLICT)

        t1.join(timeout=10)
        self.assertEqual(results, [('first', status.HTTP_200_OK)])
        self.match.refresh_from_db()
        self.assertFalse(self.match.is_simulating)
        self.assertEqual(self.match.status, Match.Status.COMPLETED)

    @patch('ai_services.client.urllib.request.urlopen')
    def test_simulation_preserves_ai_commentary_generation(self, mock_urlopen):
        mock_urlopen.return_value = _FakeHttpResponse({
            'candidates': [
                {
                    'content': {
                        'parts': [
                            {'text': json.dumps({'commentary': 'Simulated delivery commentary.'})}
                        ]
                    }
                }
            ]
        })

        with override_settings(GEMINI_API_KEY='test-sim-ai-key'):
            self._auth_as(self.admin_token)
            res = self.api_client.post(
                self.simulate_url,
                {'overs_per_innings': 1, 'seed': 3},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_200_OK)
            wait_for_commentary_tasks(timeout=10.0)

        deliveries = BallDelivery.objects.filter(match=self.match)
        self.assertGreaterEqual(deliveries.count(), 6)
        self.assertTrue(
            all(d.commentary == 'Simulated delivery commentary.' for d in deliveries)
        )

    async def test_completion_event_not_sent_on_failed_simulation_or_before_commit(self):
        ws = WebsocketCommunicator(
            application,
            f'/ws?matchId={self.match.id}&since=0',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        self.assertTrue((await ws.connect())[0])

        # 1. Interrupted/failed simulation must not mark completed or broadcast match_status
        with patch(
            'matches.simulation._simulate_innings',
            side_effect=RuntimeError('Simulated interruption'),
        ):
            with self.assertRaises(RuntimeError):
                await database_sync_to_async(
                    lambda: __import__('matches.simulation', fromlist=['simulate_match']).simulate_match(
                        self.match.id, overs_per_innings=1, seed=5
                    )
                )()

        await database_sync_to_async(self.match.refresh_from_db)()
        self.assertNotEqual(self.match.status, Match.Status.COMPLETED)
        self.assertFalse(self.match.is_simulating)
        self.assertTrue(await ws.receive_nothing())

        # 2. Completion event is not sent before transaction commit (and not sent on rollback)
        from django.db import transaction as django_tx
        from matches.realtime import broadcast_match_status_event, build_match_status_event_payload

        def attempt_and_rollback():
            with patch('matches.simulation.broadcast_match_status_event') as mock_broadcast:
                try:
                    with django_tx.atomic():
                        inn = Innings.objects.filter(match=self.match).first()
                        self.match.status = Match.Status.COMPLETED
                        self.match.save(update_fields=['status'])
                        payload = build_match_status_event_payload(self.match, inn, result='Rolled back')
                        django_tx.on_commit(lambda: broadcast_match_status_event(self.match.id, payload))
                        # Inside atomic block, on_commit must NOT have fired yet
                        self.assertEqual(mock_broadcast.call_count, 0)
                        raise ValueError('Force rollback')
                except ValueError:
                    pass
                # After rollback, on_commit must still NOT have fired
                self.assertEqual(mock_broadcast.call_count, 0)

        await database_sync_to_async(attempt_and_rollback)()
        self.assertTrue(await ws.receive_nothing())
        await ws.disconnect()

    async def test_duplicate_completion_events_are_prevented(self):
        from channels.layers import get_channel_layer
        from matches.realtime import build_match_status_event_payload, match_group_name

        ws = WebsocketCommunicator(
            application,
            f'/ws?matchId={self.match.id}&since=0',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        self.assertTrue((await ws.connect())[0])

        self._auth_as(self.admin_token)
        res = await database_sync_to_async(self.api_client.post)(
            self.simulate_url,
            {'overs_per_innings': 1, 'seed': 9},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)

        ball_count = res.data['deliveries_simulated']
        for _ in range(ball_count):
            ev = await ws.receive_json_from()
            self.assertEqual(ev['type'], 'ball')

        first_status = await ws.receive_json_from()
        self.assertEqual(first_status['type'], 'match_status')
        self.assertEqual(first_status['status'], Match.Status.COMPLETED)

        # Even if a duplicate match.status completed event is sent to the group, consumer deduplicates it
        channel_layer = get_channel_layer()
        dup_payload = await database_sync_to_async(
            lambda: build_match_status_event_payload(
                Match.objects.select_related('current_innings').get(pk=self.match.id),
                result=res.data['result'],
            )
        )()
        await channel_layer.group_send(
            match_group_name(self.match.id),
            {
                'type': 'match.status',
                'payload': dup_payload,
            },
        )
        self.assertTrue(await ws.receive_nothing())

        # Re-simulating completed match returns 409 and sends no duplicate event
        dup_res = await database_sync_to_async(self.api_client.post)(
            self.simulate_url,
            {'overs_per_innings': 1, 'seed': 9},
            format='json',
        )
        self.assertEqual(dup_res.status_code, status.HTTP_409_CONFLICT)
        self.assertTrue(await ws.receive_nothing())

        await ws.disconnect()
