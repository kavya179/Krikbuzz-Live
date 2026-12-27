"""
Automated tests for Phase 5 Over Predictions, Locking, Scoring, and Leaderboard APIs.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from matches.models import Innings, Match
from predictions.models import LeaderboardEntry, Prediction

User = get_user_model()


class PredictionsAndLeaderboardTests(APITestCase):
    """Test suite for predictions, locking, cricket over scoring, and leaderboards."""

    def setUp(self):
        self.password = 'CricketUser#2026'
        self.admin_user = User.objects.create_superuser(
            email='admin@krikbuzz.live',
            name='Match Admin',
            password=self.password,
        )
        self.fan_a = User.objects.create_user(
            email='fana@krikbuzz.live',
            name='Fan Alpha',
            password=self.password,
        )
        self.fan_b = User.objects.create_user(
            email='fanb@krikbuzz.live',
            name='Fan Bravo',
            password=self.password,
        )
        self.fan_c = User.objects.create_user(
            email='fanc@krikbuzz.live',
            name='Fan Charlie',
            password=self.password,
        )

        self.admin_token = str(RefreshToken.for_user(self.admin_user).access_token)
        self.fan_a_token = str(RefreshToken.for_user(self.fan_a).access_token)
        self.fan_b_token = str(RefreshToken.for_user(self.fan_b).access_token)
        self.fan_c_token = str(RefreshToken.for_user(self.fan_c).access_token)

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

        self.predictions_url = reverse('match-predictions', kwargs={'match_id': self.match.id})
        self.leaderboard_url = reverse('match-leaderboard', kwargs={'match_id': self.match.id})
        self.balls_url = reverse('match-balls', kwargs={'match_id': self.match.id})

    def _auth_as(self, token=None):
        if token:
            self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        else:
            self.client.credentials()

    def _record_ball(self, payload):
        self._auth_as(self.admin_token)
        res = self.client.post(self.balls_url, payload, format='json')
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        return res

    def test_prediction_requires_authenticated_fan_role(self):
        payload = {'predicted_bucket': '6-10', 'over_number': 0}

        # Unauthenticated -> 401
        self._auth_as(None)
        unauth = self.client.post(self.predictions_url, payload, format='json')
        self.assertEqual(unauth.status_code, status.HTTP_401_UNAUTHORIZED)

        # Admin user -> 403 (fan role required)
        self._auth_as(self.admin_token)
        admin_res = self.client.post(self.predictions_url, payload, format='json')
        self.assertEqual(admin_res.status_code, status.HTTP_403_FORBIDDEN)

        # Fan user -> 201
        self._auth_as(self.fan_a_token)
        fan_res = self.client.post(self.predictions_url, payload, format='json')
        self.assertEqual(fan_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(fan_res.data['predicted_bucket'], '6-10')
        self.assertEqual(fan_res.data['over_number'], 0)
        self.assertFalse(fan_res.data['is_locked'])

    def test_invalid_and_duplicate_predictions_are_rejected(self):
        self._auth_as(self.fan_a_token)

        # Invalid bucket
        bad_bucket = self.client.post(
            self.predictions_url,
            {'predicted_bucket': '12-20', 'over_number': 0},
            format='json',
        )
        self.assertEqual(bad_bucket.status_code, status.HTTP_400_BAD_REQUEST)

        # Negative over_number
        bad_over = self.client.post(
            self.predictions_url,
            {'predicted_bucket': '0-5', 'over_number': -1},
            format='json',
        )
        self.assertEqual(bad_over.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid prediction for over 0
        first = self.client.post(
            self.predictions_url,
            {'predicted_bucket': '0-5', 'over_number': 0},
            format='json',
        )
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        # Duplicate prediction for same innings & over -> 400
        duplicate = self.client.post(
            self.predictions_url,
            {'predicted_bucket': '6-10', 'over_number': 0},
            format='json',
        )
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)

        # Different over is allowed
        next_over = self.client.post(
            self.predictions_url,
            {'predicted_bucket': '11+', 'over_number': 1},
            format='json',
        )
        self.assertEqual(next_over.status_code, status.HTTP_201_CREATED)

        # Same over number in Innings 2 is allowed
        innings2 = Innings.objects.create(
            match=self.match,
            batting_team='Australia',
            bowling_team='India',
            innings_number=2,
        )
        inn2_res = self.client.post(
            self.predictions_url,
            {'innings_id': innings2.id, 'over_number': 0, 'predicted_bucket': '6-10'},
            format='json',
        )
        self.assertEqual(inn2_res.status_code, status.HTTP_201_CREATED)

    def test_predictions_lock_automatically_when_over_starts_even_on_wide(self):
        self._auth_as(self.fan_a_token)
        p_res = self.client.post(
            self.predictions_url,
            {'predicted_bucket': '6-10', 'over_number': 0},
            format='json',
        )
        self.assertEqual(p_res.status_code, status.HTTP_201_CREATED)

        # First ball of over 0 is a wide (legal_balls stays 0, but over 0 has started!)
        self._record_ball({'runs': 0, 'extra_type': 'wide', 'extras': 1})

        # Existing prediction is now locked
        pred = Prediction.objects.get(pk=p_res.data['id'])
        self.assertTrue(pred.is_locked)

        # Late prediction for over 0 is rejected
        self._auth_as(self.fan_b_token)
        late_res = self.client.post(
            self.predictions_url,
            {'predicted_bucket': '0-5', 'over_number': 0},
            format='json',
        )
        self.assertEqual(late_res.status_code, status.HTTP_400_BAD_REQUEST)

        # Default omitted over_number automatically selects next unstarted over (over 1)
        next_res = self.client.post(
            self.predictions_url,
            {'predicted_bucket': '11+'},
            format='json',
        )
        self.assertEqual(next_res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(next_res.data['over_number'], 1)

    def test_completed_match_and_all_out_innings_reject_predictions(self):
        self.innings1.wickets = 10
        self.innings1.save(update_fields=['wickets'])

        self._auth_as(self.fan_a_token)
        all_out = self.client.post(
            self.predictions_url,
            {'predicted_bucket': '0-5', 'over_number': 0},
            format='json',
        )
        self.assertEqual(all_out.status_code, status.HTTP_400_BAD_REQUEST)

        self.innings1.wickets = 2
        self.innings1.save(update_fields=['wickets'])
        self.match.status = Match.Status.COMPLETED
        self.match.save(update_fields=['status'])

        completed = self.client.post(
            self.predictions_url,
            {'predicted_bucket': '0-5', 'over_number': 0},
            format='json',
        )
        self.assertEqual(completed.status_code, status.HTTP_400_BAD_REQUEST)

    def test_over_scoring_with_extras_and_leaderboard_updates(self):
        # Over 0 predictions:
        # Fan A: 11+ (will be exact -> 10 pts)
        # Fan B: 6-10 (will be adjacent -> 3 pts)
        # Fan C: 0-5 (will be non-adjacent -> 0 pts)
        self._auth_as(self.fan_a_token)
        self.assertEqual(
            self.client.post(
                self.predictions_url, {'over_number': 0, 'predicted_bucket': '11+'}
            ).status_code,
            status.HTTP_201_CREATED,
        )
        self._auth_as(self.fan_b_token)
        self.assertEqual(
            self.client.post(
                self.predictions_url, {'over_number': 0, 'predicted_bucket': '6-10'}
            ).status_code,
            status.HTTP_201_CREATED,
        )
        self._auth_as(self.fan_c_token)
        self.assertEqual(
            self.client.post(
                self.predictions_url, {'over_number': 0, 'predicted_bucket': '0-5'}
            ).status_code,
            status.HTTP_201_CREATED,
        )

        # Bowl Over 0: 2 (legal) + 1 (wide) + 4+1 (no_ball) + 1 (bye, legal) + 2 (leg_bye, legal) + 0,0,0 (3 legal)
        # Total legal balls = 6, Total actual runs = 2 + 1 + 5 + 1 + 2 + 0 + 0 + 0 = 11 -> bucket '11+'
        deliveries_over_0 = [
            {'runs': 2, 'extra_type': 'none'},
            {'runs': 0, 'extra_type': 'wide', 'extras': 1},
            {'runs': 4, 'extra_type': 'no_ball', 'extras': 1},
            {'runs': 0, 'extra_type': 'bye', 'extras': 1},
            {'runs': 0, 'extra_type': 'leg_bye', 'extras': 2},
            {'runs': 0, 'extra_type': 'none'},
            {'runs': 0, 'extra_type': 'none'},
        ]
        for ball in deliveries_over_0:
            self._record_ball(ball)

        # Only 5 legal balls bowled so far -> leaderboard must NOT be scored yet
        self._auth_as(None)
        mid_lb = self.client.get(self.leaderboard_url)
        self.assertEqual(mid_lb.status_code, status.HTTP_200_OK)
        self.assertEqual(mid_lb.data['leaderboard'], [])

        # 6th legal ball completes Over 0
        self._record_ball({'runs': 0, 'extra_type': 'none'})

        # Public leaderboard reflects Over 0 scores
        self._auth_as(None)
        lb_after_0 = self.client.get(self.leaderboard_url)
        self.assertEqual(lb_after_0.status_code, status.HTTP_200_OK)
        rows_0 = lb_after_0.data['leaderboard']
        self.assertEqual(
            [(r['name'], r['total_points'], r['rank']) for r in rows_0],
            [('Fan Alpha', 10, 1), ('Fan Bravo', 3, 2), ('Fan Charlie', 0, 3)],
        )

        # Predictions for Over 1 (still open right after Over 0 completes at legal_balls=6)
        self._auth_as(self.fan_a_token)
        self.assertEqual(
            self.client.post(
                self.predictions_url, {'over_number': 1, 'predicted_bucket': '11+'}
            ).status_code,
            status.HTTP_201_CREATED,
        )
        self._auth_as(self.fan_b_token)
        self.assertEqual(
            self.client.post(
                self.predictions_url, {'over_number': 1, 'predicted_bucket': '0-5'}
            ).status_code,
            status.HTTP_201_CREATED,
        )
        self._auth_as(self.fan_c_token)
        self.assertEqual(
            self.client.post(
                self.predictions_url, {'over_number': 1, 'predicted_bucket': '6-10'}
            ).status_code,
            status.HTTP_201_CREATED,
        )

        # Bowl Over 1: 6 legal balls scoring 4 total runs -> bucket '0-5'
        # Fan A (11+) -> +0 (total 10)
        # Fan B (0-5) -> +10 (total 13, rank 1!)
        # Fan C (6-10) -> +3 (total 3)
        for runs in (1, 0, 2, 0, 1, 0):
            self._record_ball({'runs': runs})

        self._auth_as(None)
        lb_after_1 = self.client.get(self.leaderboard_url)
        self.assertEqual(lb_after_1.status_code, status.HTTP_200_OK)
        rows_1 = lb_after_1.data['leaderboard']
        self.assertEqual(
            [
                (r['name'], r['total_points'], r['scored_predictions'], r['exact_hits'], r['rank'])
                for r in rows_1
            ],
            [
                ('Fan Bravo', 13, 2, 1, 1),
                ('Fan Alpha', 10, 2, 1, 2),
                ('Fan Charlie', 3, 2, 0, 3),
            ],
        )

        # Fan can inspect their own scored predictions
        self._auth_as(self.fan_b_token)
        my_preds = self.client.get(self.predictions_url)
        self.assertEqual(my_preds.status_code, status.HTTP_200_OK)
        self.assertEqual(len(my_preds.data), 2)
        self.assertEqual(my_preds.data[0]['actual_runs'], 11)
        self.assertEqual(my_preds.data[0]['actual_bucket'], '11+')
        self.assertEqual(my_preds.data[0]['points_awarded'], 3)
        self.assertEqual(my_preds.data[1]['actual_runs'], 4)
        self.assertEqual(my_preds.data[1]['actual_bucket'], '0-5')
        self.assertEqual(my_preds.data[1]['points_awarded'], 10)
        self.assertEqual(LeaderboardEntry.objects.filter(match=self.match).count(), 3)
