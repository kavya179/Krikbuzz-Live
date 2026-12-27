"""
Automated tests for Match management, Innings scoreboard, BallDelivery replay, and permissions.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from matches.models import BallDelivery, Innings, Match

User = get_user_model()


class MatchAndScoreboardTests(APITestCase):
    """Test suite for Phase 3 match management and live scoreboard APIs."""

    def setUp(self):
        self.password = 'CricketAdmin#2026'
        self.admin_user = User.objects.create_superuser(
            email='admin@krikbuzz.live',
            name='Match Admin',
            password=self.password,
        )
        self.fan_user = User.objects.create_user(
            email='fan@krikbuzz.live',
            name='Cricket Fan',
            password=self.password,
        )
        self.admin_token = str(RefreshToken.for_user(self.admin_user).access_token)
        self.fan_token = str(RefreshToken.for_user(self.fan_user).access_token)

        self.matches_url = reverse('match-list-create')
        self.start_time = timezone.now() + timedelta(hours=2)

    def _auth_as(self, token=None):
        if token:
            self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        else:
            self.client.credentials()

    def _create_match(self, status_val=Match.Status.UPCOMING):
        return Match.objects.create(
            team_a='India',
            team_b='Australia',
            status=status_val,
            venue='Melbourne Cricket Ground',
            start_time=self.start_time,
        )

    def test_public_can_list_and_retrieve_matches(self):
        match = self._create_match(Match.Status.LIVE)
        innings = Innings.objects.create(
            match=match,
            batting_team='India',
            bowling_team='Australia',
            innings_number=1,
            total_runs=45,
            wickets=1,
            legal_balls=30,
        )
        match.current_innings = innings
        match.save(update_fields=['current_innings'])

        list_res = self.client.get(self.matches_url)
        self.assertEqual(list_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_res.data), 1)
        self.assertEqual(list_res.data[0]['team_a'], 'India')
        self.assertEqual(list_res.data[0]['current_innings']['overs'], '5.0')
        self.assertEqual(list_res.data[0]['current_innings']['run_rate'], 9.0)
        self.assertEqual(len(list_res.data[0]['innings']), 1)

        detail_url = reverse('match-detail', kwargs={'match_id': match.id})
        detail_res = self.client.get(detail_url)
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data['venue'], 'Melbourne Cricket Ground')
        self.assertEqual(len(detail_res.data['innings']), 1)

        live_filter_res = self.client.get(f'{self.matches_url}?status=live')
        self.assertEqual(live_filter_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(live_filter_res.data), 1)

        bad_filter_res = self.client.get(f'{self.matches_url}?status=paused')
        self.assertEqual(bad_filter_res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_match_creation_requires_admin_role(self):
        payload = {
            'team_a': 'England',
            'team_b': 'South Africa',
            'status': 'upcoming',
            'venue': "Lord's",
            'start_time': self.start_time.isoformat(),
        }

        # Unauthenticated -> 401
        self._auth_as(None)
        unauth_res = self.client.post(self.matches_url, payload, format='json')
        self.assertEqual(unauth_res.status_code, status.HTTP_401_UNAUTHORIZED)

        # Authenticated fan -> 403
        self._auth_as(self.fan_token)
        fan_res = self.client.post(self.matches_url, payload, format='json')
        self.assertEqual(fan_res.status_code, status.HTTP_403_FORBIDDEN)

        # Authenticated admin -> 201
        self._auth_as(self.admin_token)
        admin_res = self.client.post(self.matches_url, payload, format='json')
        self.assertEqual(admin_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(admin_res.data['team_a'], 'England')
        self.assertEqual(admin_res.data['team_b'], 'South Africa')

    def test_match_creation_rejects_same_teams(self):
        self._auth_as(self.admin_token)
        res = self.client.post(
            self.matches_url,
            {
                'team_a': 'India',
                'team_b': 'india',
                'venue': 'Wankhede',
                'start_time': self.start_time.isoformat(),
            },
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

    def test_innings_creation_and_ball_recording_permissions(self):
        match = self._create_match()
        innings_url = reverse('match-innings-create', kwargs={'match_id': match.id})
        balls_url = reverse('match-balls', kwargs={'match_id': match.id})

        self._auth_as(self.fan_token)
        self.assertEqual(
            self.client.post(
                innings_url,
                {'batting_team': 'India', 'bowling_team': 'Australia'},
                format='json',
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(balls_url, {'runs': 4}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

        self._auth_as(self.admin_token)
        res = self.client.post(
            innings_url,
            {'batting_team': 'India', 'bowling_team': 'Australia'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['innings_number'], 1)
        match.refresh_from_db()
        self.assertEqual(match.status, Match.Status.LIVE)
        self.assertEqual(match.current_innings_id, res.data['id'])

    def test_overs_run_rate_wickets_and_illegal_deliveries_calculation(self):
        match = self._create_match()
        innings = Innings.objects.create(
            match=match,
            batting_team='India',
            bowling_team='Australia',
            innings_number=1,
        )
        match.current_innings = innings
        match.status = Match.Status.LIVE
        match.save(update_fields=['current_innings', 'status'])

        self._auth_as(self.admin_token)
        balls_url = reverse('match-balls', kwargs={'match_id': match.id})

        # 1. Legal delivery: 4 runs (seq 1, 0.1)
        r1 = self.client.post(
            balls_url,
            {'runs': 4, 'commentary': 'Crisp cover drive for four.'},
            format='json',
        )
        self.assertEqual(r1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r1.data['innings']['total_runs'], 4)
        self.assertEqual(r1.data['innings']['legal_balls'], 1)
        self.assertEqual(r1.data['innings']['overs'], '0.1')

        # 2. Wide delivery: 1 extra (seq 2, must NOT count as legal ball)
        r2 = self.client.post(
            balls_url,
            {'runs': 0, 'extra_type': 'wide', 'extras': 1, 'commentary': 'Wide down leg.'},
            format='json',
        )
        self.assertEqual(r2.status_code, status.HTTP_201_CREATED)
        self.assertFalse(r2.data['delivery']['is_legal_delivery'])
        self.assertEqual(r2.data['innings']['total_runs'], 5)
        self.assertEqual(r2.data['innings']['legal_balls'], 1)
        self.assertEqual(r2.data['innings']['overs'], '0.1')

        # 3. No-ball hit for 6: 6 runs + 1 extra (seq 3, must NOT count as legal ball)
        r3 = self.client.post(
            balls_url,
            {'runs': 6, 'extra_type': 'no_ball', 'extras': 1, 'commentary': 'No ball, six!'},
            format='json',
        )
        self.assertEqual(r3.status_code, status.HTTP_201_CREATED)
        self.assertFalse(r3.data['delivery']['is_legal_delivery'])
        self.assertEqual(r3.data['innings']['total_runs'], 12)
        self.assertEqual(r3.data['innings']['legal_balls'], 1)
        self.assertEqual(r3.data['innings']['overs'], '0.1')

        # 4. Legal wicket delivery (seq 4, 0.2)
        r4 = self.client.post(
            balls_url,
            {
                'runs': 0,
                'is_wicket': True,
                'wicket_details': {'kind': 'bowled', 'player_out': 'Gill'},
                'commentary': 'Clean bowled!',
            },
            format='json',
        )
        self.assertEqual(r4.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r4.data['innings']['wickets'], 1)
        self.assertEqual(r4.data['innings']['legal_balls'], 2)
        self.assertEqual(r4.data['innings']['overs'], '0.2')
        self.assertEqual(r4.data['innings']['run_rate'], 36.0)

        # 5-8: Four more legal dot/run balls to complete 1.0 over (total 6 legal balls)
        for runs in (1, 0, 2, 3):
            res = self.client.post(balls_url, {'runs': runs}, format='json')
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        innings.refresh_from_db()
        self.assertEqual(innings.legal_balls, 6)
        self.assertEqual(innings.overs, '1.0')
        self.assertEqual(innings.total_runs, 18)
        self.assertEqual(innings.wickets, 1)
        self.assertEqual(innings.run_rate, 18.0)

        # 9. Next legal ball starts over 1 (overs -> 1.1)
        r9 = self.client.post(balls_url, {'runs': 2}, format='json')
        self.assertEqual(r9.status_code, status.HTTP_201_CREATED)
        self.assertEqual(r9.data['delivery']['over_number'], 1)
        self.assertEqual(r9.data['delivery']['ball_number'], 1)
        self.assertEqual(r9.data['innings']['overs'], '1.1')
        self.assertEqual(r9.data['innings']['run_rate'], round((20 * 6) / 7, 2))

    def test_sequence_numbers_must_be_unique_and_increasing_per_innings(self):
        match = self._create_match(Match.Status.LIVE)
        innings = Innings.objects.create(
            match=match,
            batting_team='India',
            bowling_team='Australia',
            innings_number=1,
        )
        match.current_innings = innings
        match.save(update_fields=['current_innings'])

        self._auth_as(self.admin_token)
        balls_url = reverse('match-balls', kwargs={'match_id': match.id})

        first = self.client.post(balls_url, {'sequence_number': 1, 'runs': 1}, format='json')
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        # Duplicate sequence_number rejected
        dup = self.client.post(balls_url, {'sequence_number': 1, 'runs': 2}, format='json')
        self.assertEqual(dup.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('sequence_number', dup.data)

        # Decreasing sequence_number rejected
        higher = self.client.post(balls_url, {'sequence_number': 5, 'runs': 4}, format='json')
        self.assertEqual(higher.status_code, status.HTTP_201_CREATED)

        lower = self.client.post(balls_url, {'sequence_number': 3, 'runs': 1}, format='json')
        self.assertEqual(lower.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('sequence_number', lower.data)

        # Model-level UniqueConstraint check
        with self.assertRaises(IntegrityError):
            BallDelivery.objects.create(
                innings=innings,
                sequence_number=5,
                over_number=0,
                ball_number=3,
                runs=0,
            )

    def test_ball_replay_orders_by_sequence_and_filters_with_since(self):
        match = self._create_match(Match.Status.LIVE)
        innings = Innings.objects.create(
            match=match,
            batting_team='India',
            bowling_team='Australia',
            innings_number=1,
        )
        match.current_innings = innings
        match.save(update_fields=['current_innings'])

        self._auth_as(self.admin_token)
        balls_url = reverse('match-balls', kwargs={'match_id': match.id})
        for idx in range(1, 6):
            res = self.client.post(
                balls_url,
                {'runs': idx, 'commentary': f'Ball {idx}'},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # Public replay endpoint (no auth required)
        self._auth_as(None)
        all_res = self.client.get(f'{balls_url}?since=0')
        self.assertEqual(all_res.status_code, status.HTTP_200_OK)
        self.assertEqual([b['sequence_number'] for b in all_res.data], [1, 2, 3, 4, 5])

        replay_res = self.client.get(f'{balls_url}?since=3')
        self.assertEqual(replay_res.status_code, status.HTTP_200_OK)
        self.assertEqual([b['sequence_number'] for b in replay_res.data], [4, 5])

        bad_since = self.client.get(f'{balls_url}?since=-1')
        self.assertEqual(bad_since.status_code, status.HTTP_400_BAD_REQUEST)

    def test_multi_innings_balls_replay_uses_global_match_sequence_and_preserves_innings_filter(self):
        match = self._create_match(Match.Status.LIVE)
        innings1 = Innings.objects.create(
            match=match,
            batting_team='India',
            bowling_team='Australia',
            innings_number=1,
        )
        innings2 = Innings.objects.create(
            match=match,
            batting_team='Australia',
            bowling_team='India',
            innings_number=2,
        )
        match.current_innings = innings1
        match.save(update_fields=['current_innings'])

        self._auth_as(self.admin_token)
        balls_url = reverse('match-balls', kwargs={'match_id': match.id})
        for idx in range(1, 4):
            res = self.client.post(
                balls_url,
                {'innings_id': innings1.id, 'runs': idx},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)
            self.assertEqual(res.data['delivery']['match_sequence'], idx)

        for idx in range(1, 4):
            res = self.client.post(
                balls_url,
                {'innings_id': innings2.id, 'runs': idx},
                format='json',
            )
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)
            self.assertEqual(res.data['delivery']['sequence_number'], idx)
            self.assertEqual(res.data['delivery']['match_sequence'], idx + 3)

        self._auth_as(None)
        # Global replay with since=0 exposes match_sequence across innings
        all_res = self.client.get(f'{balls_url}?since=0')
        self.assertEqual(all_res.status_code, status.HTTP_200_OK)
        self.assertEqual([b['match_sequence'] for b in all_res.data], [1, 2, 3, 4, 5, 6])
        self.assertEqual([b['sequence_number'] for b in all_res.data], [1, 2, 3, 1, 2, 3])

        # Global replay after nonzero global sequence (4) returns innings 2 balls 2 & 3 (match_sequence 5 & 6)
        global_replay = self.client.get(f'{balls_url}?since=4')
        self.assertEqual(global_replay.status_code, status.HTTP_200_OK)
        self.assertEqual([b['match_sequence'] for b in global_replay.data], [5, 6])
        self.assertEqual([b['innings_number'] for b in global_replay.data], [2, 2])
        self.assertEqual([b['sequence_number'] for b in global_replay.data], [2, 3])

        # Explicit innings filter preserves per-innings sequence_number replay
        inn2_replay = self.client.get(f'{balls_url}?innings=2&since=1')
        self.assertEqual(inn2_replay.status_code, status.HTTP_200_OK)
        self.assertEqual([b['sequence_number'] for b in inn2_replay.data], [2, 3])
        self.assertEqual([b['match_sequence'] for b in inn2_replay.data], [5, 6])

        # Invalid innings param -> 400
        self.assertEqual(self.client.get(f'{balls_url}?innings=0').status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self.client.get(f'{balls_url}?innings=abc').status_code, status.HTTP_400_BAD_REQUEST)

    def test_wide_requires_extra_run_and_completed_match_blocks_deliveries(self):
        match = self._create_match(Match.Status.LIVE)
        innings = Innings.objects.create(
            match=match,
            batting_team='India',
            bowling_team='Australia',
            innings_number=1,
        )
        match.current_innings = innings
        match.save(update_fields=['current_innings'])

        self._auth_as(self.admin_token)
        balls_url = reverse('match-balls', kwargs={'match_id': match.id})

        zero_wide = self.client.post(
            balls_url,
            {'extra_type': 'wide', 'extras': 0},
            format='json',
        )
        self.assertEqual(zero_wide.status_code, status.HTTP_400_BAD_REQUEST)

        detail_url = reverse('match-detail', kwargs={'match_id': match.id})
        complete_res = self.client.patch(
            detail_url,
            {'status': Match.Status.COMPLETED},
            format='json',
        )
        self.assertEqual(complete_res.status_code, status.HTTP_200_OK)

        blocked = self.client.post(balls_url, {'runs': 1}, format='json')
        self.assertEqual(blocked.status_code, status.HTTP_400_BAD_REQUEST)

    def test_required_phase9_endpoints_accept_without_trailing_slash(self):
        self._auth_as(None)
        self.assertEqual(self.client.get('/api/health').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get('/api/matches').status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.post('/api/auth/login', {}, format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post('/api/auth/signup', {}, format='json').status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        match = Match.objects.create(
            team_a='India',
            team_b='SL',
            status=Match.Status.LIVE,
            venue='Wankhede',
            start_time=timezone.now() + timedelta(hours=1),
        )
        self.assertEqual(
            self.client.get(f'/api/matches/{match.id}/balls?since=0').status_code,
            status.HTTP_200_OK,
        )
        self.assertEqual(
            self.client.get(f'/api/matches/{match.id}/leaderboard').status_code,
            status.HTTP_200_OK,
        )
        # Unauthenticated POST hits DRF auth (401), proving route resolved without 404/500
        for suffix in ('predictions', 'chat', 'ask', 'simulate'):
            res = self.client.post(f'/api/matches/{match.id}/{suffix}', {}, format='json')
            self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)
