"""
Tests for Next Delivery Prediction Game, duplicate scoring prevention, fan stats, and global leaderboard.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from matches.models import BallDelivery, Innings, Match
from predictions.models import DeliveryPrediction, LeaderboardEntry
from predictions.services import evaluate_delivery_predictions

User = get_user_model()


class NextDeliveryPredictionTests(APITestCase):
    def setUp(self):
        self.password = 'CricketNextBall#2026'
        self.admin = User.objects.create_superuser(
            email='nb-admin@krikbuzz.live',
            name='Admin User',
            password=self.password,
        )
        self.fan_a = User.objects.create_user(
            email='nb-fana@krikbuzz.live',
            name='Fan Alpha',
            password=self.password,
        )
        self.fan_b = User.objects.create_user(
            email='nb-fanb@krikbuzz.live',
            name='Fan Bravo',
            password=self.password,
        )
        self.admin_token = str(RefreshToken.for_user(self.admin).access_token)
        self.fan_a_token = str(RefreshToken.for_user(self.fan_a).access_token)
        self.fan_b_token = str(RefreshToken.for_user(self.fan_b).access_token)

        self.match = Match.objects.create(
            team_a='India',
            team_b='Australia',
            status=Match.Status.LIVE,
            venue='MCG',
            start_time=timezone.now() + timedelta(hours=1),
        )
        self.innings = Innings.objects.create(
            match=self.match,
            batting_team='India',
            bowling_team='Australia',
            innings_number=1,
        )
        self.match.current_innings = self.innings
        self.match.save(update_fields=['current_innings'])

        self.next_ball_url = reverse('match-next-ball-predictions', kwargs={'match_id': self.match.id})
        self.balls_url = reverse('match-balls', kwargs={'match_id': self.match.id})
        self.match_lb_url = reverse('match-leaderboard', kwargs={'match_id': self.match.id})
        self.global_lb_url = reverse('global-leaderboard')
        self.my_summary_url = reverse('my-predictions-summary')

    def _auth(self, token=None):
        if token:
            self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        else:
            self.client.credentials()

    def test_requires_authenticated_fan_role(self):
        self._auth(None)
        self.assertEqual(self.client.get(self.next_ball_url).status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            self.client.post(self.next_ball_url, {'predicted_outcome': '4'}, format='json').status_code,
            status.HTTP_401_UNAUTHORIZED,
        )
        self.assertEqual(self.client.get(self.my_summary_url).status_code, status.HTTP_401_UNAUTHORIZED)

        self._auth(self.admin_token)
        self.assertEqual(self.client.get(self.next_ball_url).status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(
            self.client.post(self.next_ball_url, {'predicted_outcome': '4'}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_duplicate_late_and_future_delivery_predictions_are_rejected(self):
        self._auth(self.fan_a_token)
        ok = self.client.post(self.next_ball_url, {'predicted_outcome': 'dot'}, format='json')
        self.assertEqual(ok.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ok.data['target_sequence_number'], 1)

        # Duplicate for same delivery rejected
        dup = self.client.post(self.next_ball_url, {'predicted_outcome': '6'}, format='json')
        self.assertEqual(dup.status_code, status.HTTP_400_BAD_REQUEST)

        # Future ball > next_seq rejected
        future = self.client.post(
            self.next_ball_url,
            {'target_sequence_number': 2, 'predicted_outcome': '4'},
            format='json',
        )
        self.assertEqual(future.status_code, status.HTTP_400_BAD_REQUEST)

        # Record ball #1 -> late prediction for #1 rejected
        self._auth(self.admin_token)
        ball_res = self.client.post(self.balls_url, {'runs': 0}, format='json')
        self.assertEqual(ball_res.status_code, status.HTTP_201_CREATED)

        self._auth(self.fan_b_token)
        late = self.client.post(
            self.next_ball_url,
            {'target_sequence_number': 1, 'predicted_outcome': 'dot'},
            format='json',
        )
        self.assertEqual(late.status_code, status.HTTP_400_BAD_REQUEST)

    def test_delivery_evaluation_awards_points_prevents_double_scoring_and_updates_leaderboards(self):
        # Ball 1: Fan A predicts Four (+10), Fan B predicts Six (0)
        self._auth(self.fan_a_token)
        p1 = self.client.post(self.next_ball_url, {'predicted_outcome': '4'}, format='json')
        self.assertEqual(p1.status_code, status.HTTP_201_CREATED)

        self._auth(self.fan_b_token)
        p2 = self.client.post(self.next_ball_url, {'predicted_outcome': '6'}, format='json')
        self.assertEqual(p2.status_code, status.HTTP_201_CREATED)

        self._auth(self.admin_token)
        b1 = self.client.post(self.balls_url, {'runs': 4}, format='json')
        self.assertEqual(b1.status_code, status.HTTP_201_CREATED)
        delivery1 = BallDelivery.objects.get(pk=b1.data['delivery']['id'])

        # Calling evaluate_delivery_predictions again must be strictly idempotent (no double points)
        second_run_count = evaluate_delivery_predictions(self.innings, delivery1)
        self.assertEqual(second_run_count, 0)

        pred_a1 = DeliveryPrediction.objects.get(pk=p1.data['id'])
        pred_b1 = DeliveryPrediction.objects.get(pk=p2.data['id'])
        self.assertTrue(pred_a1.is_locked)
        self.assertTrue(pred_a1.is_scored)
        self.assertTrue(pred_a1.is_correct)
        self.assertEqual(pred_a1.actual_outcome, '4')
        self.assertEqual(pred_a1.points_awarded, 10)

        self.assertTrue(pred_b1.is_scored)
        self.assertFalse(pred_b1.is_correct)
        self.assertEqual(pred_b1.points_awarded, 0)

        # Ball 2: Wide classification check
        self._auth(self.fan_a_token)
        p3 = self.client.post(self.next_ball_url, {'predicted_outcome': 'wide'}, format='json')
        self.assertEqual(p3.status_code, status.HTTP_201_CREATED)

        self._auth(self.admin_token)
        b2 = self.client.post(
            self.balls_url,
            {'extra_type': 'wide', 'extras': 1, 'runs': 0},
            format='json',
        )
        self.assertEqual(b2.status_code, status.HTTP_201_CREATED)

        # Ball 3: Wicket
        self._auth(self.fan_b_token)
        p4 = self.client.post(self.next_ball_url, {'predicted_outcome': 'wicket'}, format='json')
        self.assertEqual(p4.status_code, status.HTTP_201_CREATED)

        self._auth(self.admin_token)
        b3 = self.client.post(
            self.balls_url,
            {'runs': 0, 'is_wicket': True, 'wicket_details': {'kind': 'bowled'}},
            format='json',
        )
        self.assertEqual(b3.status_code, status.HTTP_201_CREATED)

        # Ball 4: No-ball classification check
        self._auth(self.fan_a_token)
        p5 = self.client.post(self.next_ball_url, {'predicted_outcome': 'no_ball'}, format='json')
        self.assertEqual(p5.status_code, status.HTTP_201_CREATED)

        self._auth(self.admin_token)
        b4 = self.client.post(
            self.balls_url,
            {'extra_type': 'no_ball', 'extras': 1, 'runs': 0},
            format='json',
        )
        self.assertEqual(b4.status_code, status.HTTP_201_CREATED)

        # Check Fan A summary & global stats (30 pts, 3/3 = 100.0%)
        self._auth(self.fan_a_token)
        me_a = self.client.get(self.my_summary_url)
        self.assertEqual(me_a.status_code, status.HTTP_200_OK)
        self.assertEqual(me_a.data['summary']['total_points'], 30)
        self.assertEqual(me_a.data['summary']['correct_predictions'], 3)
        self.assertEqual(me_a.data['summary']['accuracy'], 100.0)

        # Check Fan B summary (10 pts, 1/2 = 50.0%)
        self._auth(self.fan_b_token)
        next_b = self.client.get(self.next_ball_url)
        self.assertEqual(next_b.status_code, status.HTTP_200_OK)
        self.assertEqual(next_b.data['next_sequence_number'], 5)
        self.assertEqual(next_b.data['summary']['total_points'], 10)
        self.assertEqual(next_b.data['summary']['accuracy'], 50.0)

        # Public Match & Global leaderboards rank Fan A #1 (30 pts) and Fan B #2 (10 pts)
        self._auth(None)
        match_lb = self.client.get(self.match_lb_url)
        self.assertEqual(match_lb.status_code, status.HTTP_200_OK)
        self.assertEqual([r['name'] for r in match_lb.data['leaderboard']], ['Fan Alpha', 'Fan Bravo'])
        self.assertEqual([r['total_points'] for r in match_lb.data['leaderboard']], [30, 10])

        global_lb = self.client.get(self.global_lb_url)
        self.assertEqual(global_lb.status_code, status.HTTP_200_OK)
        self.assertEqual(global_lb.data['leaderboard'][0]['total_points'], 30)
        self.assertEqual(global_lb.data['leaderboard'][0]['accuracy'], 100.0)
        self.assertEqual(global_lb.data['leaderboard'][1]['total_points'], 10)
        self.assertEqual(LeaderboardEntry.objects.count(), 2)

    def test_completed_match_marks_next_ball_unavailable_and_rejects_post(self):
        self.match.status = Match.Status.COMPLETED
        self.match.save(update_fields=['status'])

        self._auth(self.fan_a_token)
        res_get = self.client.get(self.next_ball_url)
        self.assertEqual(res_get.status_code, status.HTTP_200_OK)
        self.assertFalse(res_get.data['available'])

        res_post = self.client.post(self.next_ball_url, {'predicted_outcome': '1'}, format='json')
        self.assertEqual(res_post.status_code, status.HTTP_400_BAD_REQUEST)

    def test_empty_leaderboard_returns_200_authenticated_access_and_invalid_match_404(self):
        # Empty global and match leaderboards must return 200 with an empty list, never 404
        for token in (None, self.fan_a_token, self.admin_token):
            self._auth(token)
            g_res = self.client.get(self.global_lb_url)
            self.assertEqual(g_res.status_code, status.HTTP_200_OK)
            self.assertEqual(g_res.data, {'leaderboard': []})

            m_res = self.client.get(self.match_lb_url)
            self.assertEqual(m_res.status_code, status.HTTP_200_OK)
            self.assertEqual(m_res.data, {'match_id': self.match.id, 'leaderboard': []})

        # Invalid match ID returns clean 404
        self._auth(self.fan_a_token)
        bad_nb = self.client.get(
            reverse('match-next-ball-predictions', kwargs={'match_id': 999999})
        )
        self.assertEqual(bad_nb.status_code, status.HTTP_404_NOT_FOUND)
        bad_lb = self.client.get(
            reverse('match-leaderboard', kwargs={'match_id': 999999})
        )
        self.assertEqual(bad_lb.status_code, status.HTTP_404_NOT_FOUND)

    def test_completed_match_preserves_scoreboard_innings_balls_commentary_and_prediction_history(self):
        # Record prediction & delivery in innings 1
        self._auth(self.fan_a_token)
        p1 = self.client.post(self.next_ball_url, {'predicted_outcome': '4'}, format='json')
        self.assertEqual(p1.status_code, status.HTTP_201_CREATED)

        self._auth(self.admin_token)
        b1 = self.client.post(
            self.balls_url,
            {
                'runs': 4,
                'batsman': 'Virat Kohli',
                'bowler': 'Mitchell Starc',
                'commentary': 'Kohli punches through covers for four.',
            },
            format='json',
        )
        self.assertEqual(b1.status_code, status.HTTP_201_CREATED)

        # Create innings 2 and complete the match
        innings2 = Innings.objects.create(
            match=self.match,
            batting_team='Australia',
            bowling_team='India',
            innings_number=2,
        )
        b2 = self.client.post(
            self.balls_url,
            {'innings_id': innings2.id, 'runs': 2, 'commentary': 'Two runs taken.'},
            format='json',
        )
        self.assertEqual(b2.status_code, status.HTTP_201_CREATED)

        patch_res = self.client.patch(
            reverse('match-detail', kwargs={'match_id': self.match.id}),
            {'status': Match.Status.COMPLETED},
            format='json',
        )
        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)

        # 1. Final scoreboard, all innings, and computed winner/result remain accessible
        self._auth(None)
        detail_res = self.client.get(reverse('match-detail', kwargs={'match_id': self.match.id}))
        self.assertEqual(detail_res.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_res.data['status'], Match.Status.COMPLETED)
        self.assertEqual(len(detail_res.data['innings']), 2)
        self.assertEqual(detail_res.data['result'], 'India won by 2 run(s)')

        # 2. Ball-by-ball history and stored commentary remain accessible
        balls_res = self.client.get(f'{self.balls_url}?since=0')
        self.assertEqual(balls_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(balls_res.data), 2)
        self.assertEqual(balls_res.data[0]['commentary'], 'Kohli punches through covers for four.')

        # 3. Prediction history & points preserved; new predictions rejected with closed message
        self._auth(self.fan_a_token)
        nb_get = self.client.get(self.next_ball_url)
        self.assertEqual(nb_get.status_code, status.HTTP_200_OK)
        self.assertFalse(nb_get.data['available'])
        self.assertEqual(
            nb_get.data['unavailable_reason'],
            'This match has ended. New predictions are closed.',
        )
        self.assertEqual(nb_get.data['summary']['total_points'], 10)
        self.assertEqual(nb_get.data['match_summary']['total_points'], 10)
        self.assertEqual(len(nb_get.data['predictions']), 1)
        self.assertEqual(nb_get.data['predictions'][0]['points_awarded'], 10)

        nb_post = self.client.post(self.next_ball_url, {'predicted_outcome': '6'}, format='json')
        self.assertEqual(nb_post.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('This match has ended. New predictions are closed.', str(nb_post.data))

        over_post = self.client.post(
            reverse('match-predictions', kwargs={'match_id': self.match.id}),
            {'predicted_bucket': '6-10', 'over_number': 1},
            format='json',
        )
        self.assertEqual(over_post.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('This match has ended. New predictions are closed.', str(over_post.data))
