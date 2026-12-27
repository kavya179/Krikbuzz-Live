"""
Automated tests for Phase 7: AI Commentary and Ask the Match.
Mocks Gemini HTTP calls so tests are deterministic and offline-safe.
"""

from datetime import timedelta
import io
import json
import urllib.error
from unittest.mock import patch

from channels.db import database_sync_to_async
from channels.testing import WebsocketCommunicator
from django.contrib.auth import get_user_model
from django.core.cache import cache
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

User = get_user_model()

IN_MEMORY_CHANNEL_LAYERS = {
    'default': {
        'BACKEND': 'channels.layers.InMemoryChannelLayer',
    },
}


class _FakeHttpResponse:
    """Minimal context-manager mock for urllib.request.urlopen responses."""

    def __init__(self, payload: dict):
        self._raw = json.dumps(payload).encode('utf-8')

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False


def _gemini_text_response(inner_payload: dict):
    return _FakeHttpResponse({
        'candidates': [
            {
                'content': {
                    'parts': [{'text': json.dumps(inner_payload)}]
                }
            }
        ]
    })


@override_settings(
    CHANNEL_LAYERS=IN_MEMORY_CHANNEL_LAYERS,
    GEMINI_API_KEY='test-gemini-phase7-key',
    GEMINI_MODEL='gemini-2.5-flash',
)
class AiCommentaryAndAskMatchTests(TransactionTestCase):
    """Tests for async AI commentary generation and POST /api/matches/{id}/ask/."""

    def setUp(self):
        cache.clear()
        self.api_client = APIClient()
        self.password = 'CricketAI#2026'
        self.admin_user = User.objects.create_superuser(
            email='ai-admin@krikbuzz.live',
            name='AI Admin',
            password=self.password,
        )
        self.fan_user = User.objects.create_user(
            email='ai-fan@krikbuzz.live',
            name='AI Fan',
            password=self.password,
        )
        self.admin_token = str(RefreshToken.for_user(self.admin_user).access_token)
        self.fan_token = str(RefreshToken.for_user(self.fan_user).access_token)

        self.match = Match.objects.create(
            team_a='India',
            team_b='Australia',
            status=Match.Status.LIVE,
            venue='Wankhede Stadium',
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

        self.balls_url = reverse('match-balls', kwargs={'match_id': self.match.id})
        self.ask_url = reverse('match-ask', kwargs={'match_id': self.match.id})
        self.summary_url = reverse('match-summary', kwargs={'match_id': self.match.id})

    async def asyncTearDown(self):
        await database_sync_to_async(wait_for_commentary_tasks)()
        await database_sync_to_async(cache.clear)()
        await database_sync_to_async(connections.close_all)()
        await super().asyncTearDown()

    def _auth_as(self, token=None):
        if token:
            self.api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        else:
            self.api_client.credentials()

    def _post_ball(self, payload):
        self._auth_as(self.admin_token)
        return self.api_client.post(self.balls_url, payload, format='json')

    def _post_ask(self, payload, url=None):
        return self.api_client.post(url or self.ask_url, payload, format='json')

    @patch('ai_services.client.urllib.request.urlopen')
    def test_ball_delivery_generates_and_stores_grounded_ai_commentary(self, mock_urlopen):
        mock_urlopen.return_value = _gemini_text_response({
            'commentary': 'India move to 4/0 in 0.1 overs with four runs off the first legal delivery.'
        })

        res = self._post_ball({'runs': 4, 'extra_type': 'none'})
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        wait_for_commentary_tasks()

        delivery = BallDelivery.objects.get(pk=res.data['delivery']['id'])
        self.assertEqual(
            delivery.commentary,
            'India move to 4/0 in 0.1 overs with four runs off the first legal delivery.',
        )
        self.assertEqual(res.data['delivery']['commentary_status'], BallDelivery.CommentaryStatus.PENDING)
        self.assertEqual(delivery.commentary_status, BallDelivery.CommentaryStatus.READY)

        # Ensure Gemini prompt included factual delivery/scoreboard data and key was sent via header
        called_req = mock_urlopen.call_args[0][0]
        self.assertNotIn('test-gemini-phase7-key', called_req.full_url)
        self.assertEqual(called_req.get_header('X-goog-api-key'), 'test-gemini-phase7-key')
        req_body = json.loads(called_req.data.decode('utf-8'))
        prompt_text = req_body['contents'][0]['parts'][0]['text']
        self.assertIn('"total_runs": 4', prompt_text)
        self.assertIn('"batting_team": "India"', prompt_text)

    @patch('ai_services.client.urllib.request.urlopen')
    async def test_ai_commentary_failure_does_not_block_live_websocket_broadcast(self, mock_urlopen):
        mock_urlopen.side_effect = urllib.error.URLError('Gemini unreachable')

        ws = WebsocketCommunicator(
            application,
            f'/ws?matchId={self.match.id}&since=0',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        connected, _ = await ws.connect()
        self.assertTrue(connected)

        res = await database_sync_to_async(self._post_ball)({'runs': 6})
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # Live score WebSocket event arrives immediately despite Gemini failing
        ws_event = await ws.receive_json_from()
        self.assertEqual(ws_event['type'], 'ball')
        self.assertEqual(ws_event['seq'], 1)
        self.assertEqual(ws_event['scoreboard']['total_runs'], 6)
        self.assertEqual(ws_event['scoreboard']['overs'], '0.1')

        await database_sync_to_async(wait_for_commentary_tasks)()
        delivery = await database_sync_to_async(BallDelivery.objects.get)(
            pk=res.data['delivery']['id']
        )
        self.assertEqual(delivery.commentary, '')
        self.assertEqual(delivery.commentary_status, BallDelivery.CommentaryStatus.FAILED)

        # Commentary failure also sends failed status event so client stops pending spinner
        comm_ev = await ws.receive_json_from()
        self.assertEqual(comm_ev['type'], 'commentary')
        self.assertEqual(comm_ev['delivery_id'], delivery.id)
        self.assertEqual(comm_ev['commentary_status'], BallDelivery.CommentaryStatus.FAILED)

        await ws.disconnect()

    @patch('ai_services.client.urllib.request.urlopen')
    def test_ask_the_match_answers_from_stored_data_and_handles_unavailable_info(self, mock_urlopen):
        # Record a real ball in PostgreSQL first
        with override_settings(GEMINI_API_KEY=''):
            ball_res = self._post_ball({
                'runs': 4,
                'commentary': 'India strike four on the opening ball.',
            })
            self.assertEqual(ball_res.status_code, status.HTTP_201_CREATED)

        self._auth_as(self.fan_token)

        # 1. Question answerable from stored match data
        mock_urlopen.return_value = _gemini_text_response({
            'answer': 'India are 4/0 after 0.1 overs at Wankhede Stadium.'
        })
        res_avail = self._post_ask({'question': 'What is the current score and venue?'})
        self.assertEqual(res_avail.status_code, status.HTTP_200_OK)
        self.assertEqual(
            res_avail.data,
            {'answer': 'India are 4/0 after 0.1 overs at Wankhede Stadium.'},
        )

        # Verify stored match context was sent to Gemini
        called_req = mock_urlopen.call_args[0][0]
        prompt_text = json.loads(called_req.data.decode('utf-8'))['contents'][0]['parts'][0]['text']
        self.assertIn('Wankhede Stadium', prompt_text)
        self.assertIn('"total_runs": 4', prompt_text)

        # 2. Question asking for info not stored in DB (e.g., umpire name / toss winner)
        mock_urlopen.return_value = _gemini_text_response({
            'answer': 'That information is unavailable in the stored match data.'
        })
        res_unavail = self._post_ask({'question': 'Who won the toss and who are the umpires?'})
        self.assertEqual(res_unavail.status_code, status.HTTP_200_OK)
        self.assertIn('unavailable', res_unavail.data['answer'].lower())

    @patch('ai_services.client.urllib.request.urlopen')
    def test_ask_the_match_auth_validation_invalid_match_and_gemini_failure(self, mock_urlopen):
        # Unauthenticated -> 401
        self._auth_as(None)
        self.assertEqual(
            self._post_ask({'question': 'What is the score?'}).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Authenticated fan -> invalid match -> 404
        self._auth_as(self.fan_token)
        missing_url = reverse('match-ask', kwargs={'match_id': 999999})
        self.assertEqual(
            self._post_ask({'question': 'What is the score?'}, url=missing_url).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Invalid questions -> 400
        self.assertEqual(self._post_ask({}).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(self._post_ask({'question': '   '}).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            self._post_ask({'question': 'x' * 501}).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Gemini network failure -> 503 without exposing API key
        mock_urlopen.side_effect = urllib.error.URLError('timeout')
        res_err = self._post_ask({'question': 'What is the score?'})
        self.assertEqual(res_err.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertNotIn('test-gemini-phase7-key', json.dumps(res_err.data))

        # Missing Gemini API key -> 503 missing_api_key
        with override_settings(GEMINI_API_KEY=''):
            res_nokey = self._post_ask({'question': 'What is the score?'})
            self.assertEqual(res_nokey.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
            self.assertEqual(res_nokey.data['code'], 'missing_api_key')

        # Invalid API key (400 INVALID_ARGUMENT) -> 503 invalid_api_key
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url='https://generativelanguage.googleapis.com',
            code=400,
            msg='Bad Request',
            hdrs=None,
            fp=io.BytesIO(json.dumps({'error': {'message': 'API key not valid.', 'status': 'INVALID_ARGUMENT'}}).encode('utf-8')),
        )
        res_badkey = self._post_ask({'question': 'What is the score?'})
        self.assertEqual(res_badkey.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(res_badkey.data['code'], 'invalid_api_key')
        self.assertNotIn('test-gemini-phase7-key', json.dumps(res_badkey.data))

        # Quota limit (429) -> 429 quota_exceeded
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url='https://generativelanguage.googleapis.com',
            code=429,
            msg='Too Many Requests',
            hdrs=None,
            fp=io.BytesIO(json.dumps({'error': {'message': 'Quota exceeded.', 'status': 'RESOURCE_EXHAUSTED'}}).encode('utf-8')),
        )
        res_quota = self._post_ask({'question': 'What is the score?'})
        self.assertEqual(res_quota.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(res_quota.data['code'], 'quota_exceeded')

    @patch('ai_services.client.urllib.request.urlopen')
    def test_match_summary_handles_insufficient_data_caching_refresh_and_failures(self, mock_urlopen):
        # 1. Zero deliveries -> available=False without calling Gemini
        self._auth_as(None)
        empty_res = self.api_client.get(self.summary_url)
        self.assertEqual(empty_res.status_code, status.HTTP_200_OK)
        self.assertFalse(empty_res.data['available'])
        self.assertEqual(mock_urlopen.call_count, 0)

        # Record ball 1 with manual commentary
        with override_settings(GEMINI_API_KEY=''):
            self._post_ball({'runs': 4, 'commentary': 'Four off ball 1.'})

        summary_payload = {
            'innings_overview': 'India are 4/0 in 0.1 overs.',
            'batting_performance': 'India scored 4 runs with 1 boundary.',
            'bowling_performance': 'Australia bowled 1 delivery for 4 runs.',
            'important_wickets': 'No wickets have fallen yet.',
            'match_situation': 'India off to a solid start in 1st innings.',
            'highlights': ['Four on ball 1', 'Run rate 24.00', 'Zero extras'],
        }
        mock_urlopen.return_value = _gemini_text_response(summary_payload)

        # 2. First GET generates and caches summary
        self._auth_as(None)
        first_res = self.api_client.get(self.summary_url)
        self.assertEqual(first_res.status_code, status.HTTP_200_OK)
        self.assertTrue(first_res.data['available'])
        self.assertFalse(first_res.data['cached'])
        self.assertEqual(first_res.data['latest_seq'], 1)
        self.assertEqual(len(first_res.data['summary']['highlights']), 3)
        self.assertEqual(mock_urlopen.call_count, 1)

        # 3. Repeat GET and POST with same match data reuse cache (no extra Gemini call)
        cached_get = self.api_client.get(self.summary_url)
        self.assertEqual(cached_get.status_code, status.HTTP_200_OK)
        self.assertTrue(cached_get.data['cached'])
        self.assertEqual(mock_urlopen.call_count, 1)

        self._auth_as(self.fan_token)
        cached_post = self.api_client.post(self.summary_url, {}, format='json')
        self.assertEqual(cached_post.status_code, status.HTTP_200_OK)
        self.assertTrue(cached_post.data['cached'])
        self.assertEqual(mock_urlopen.call_count, 1)

        # 4. Recording a new ball invalidates cache key and refreshes summary
        with override_settings(GEMINI_API_KEY=''):
            self._post_ball({'runs': 0, 'is_wicket': True, 'commentary': 'Clean bowled!'})

        updated_payload = {
            **summary_payload,
            'innings_overview': 'India are 4/1 in 0.2 overs.',
            'important_wickets': '1st wicket fell on ball 2 (Clean bowled!).',
        }
        mock_urlopen.return_value = _gemini_text_response(updated_payload)

        self._auth_as(self.fan_token)
        refreshed_res = self.api_client.post(self.summary_url, {}, format='json')
        self.assertEqual(refreshed_res.status_code, status.HTTP_200_OK)
        self.assertFalse(refreshed_res.data['cached'])
        self.assertEqual(refreshed_res.data['latest_seq'], 2)
        self.assertEqual(mock_urlopen.call_count, 2)

        # 5. Missing GEMINI_API_KEY on uncached sequence returns 503 missing_api_key
        with override_settings(GEMINI_API_KEY=''):
            self._post_ball({'runs': 1, 'commentary': 'Single taken.'})
            res_missing = self.api_client.get(self.summary_url)
            self.assertEqual(res_missing.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
            self.assertEqual(res_missing.data['code'], 'missing_api_key')

    @override_settings(GEMINI_API_KEY='test-gemini-key')
    @patch('ai_services.client.urllib.request.urlopen')
    def test_delivery_batsman_bowler_persisted_serialized_and_passed_to_commentary(self, mock_urlopen):
        mock_urlopen.return_value = _gemini_text_response({
            'commentary': 'Starc bowls full and Kohli drives cleanly for four.'
        })
        res = self._post_ball({
            'runs': 4,
            'batsman': 'Virat Kohli',
            'bowler': 'Mitchell Starc',
        })
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['delivery']['batsman'], 'Virat Kohli')
        self.assertEqual(res.data['delivery']['bowler'], 'Mitchell Starc')
        wait_for_commentary_tasks(timeout=5.0)

        delivery = BallDelivery.objects.get(pk=res.data['delivery']['id'])
        self.assertEqual(delivery.commentary_status, BallDelivery.CommentaryStatus.READY)
        self.assertIn('Kohli', delivery.commentary)

        req_body = json.loads(mock_urlopen.call_args[0][0].data.decode('utf-8'))
        prompt_text = req_body['contents'][0]['parts'][0]['text']
        self.assertIn('Virat Kohli', prompt_text)
        self.assertIn('Mitchell Starc', prompt_text)

        balls_res = self.api_client.get(f'{self.balls_url}?since=0')
        self.assertEqual(balls_res.status_code, status.HTTP_200_OK)
        self.assertEqual(balls_res.data[0]['batsman'], 'Virat Kohli')
        self.assertEqual(balls_res.data[0]['bowler'], 'Mitchell Starc')

    @override_settings(GEMINI_API_KEY='test-gemini-key')
    @patch('ai_services.client.urllib.request.urlopen')
    def test_completed_match_ask_and_ai_summary_work_with_stored_data(self, mock_urlopen):
        with override_settings(GEMINI_API_KEY=''):
            self._post_ball({'runs': 6, 'batsman': 'Rohit Sharma', 'bowler': 'Josh Hazlewood', 'commentary': 'Six!'})

        Innings.objects.create(
            match=self.match,
            batting_team='Australia',
            bowling_team='India',
            innings_number=2,
        )
        self.match.status = Match.Status.COMPLETED
        self.match.save(update_fields=['status'])

        mock_urlopen.side_effect = [
            _gemini_text_response({'answer': 'India won by 6 run(s) after scoring 6/0 in innings 1.'}),
            _gemini_text_response({
                'innings_overview': 'India finished 6/0; Australia finished 0/0.',
                'batting_performance': 'India hit 1 six for 6 runs.',
                'bowling_performance': 'Australia bowled 0.1 overs cleanly.',
                'important_wickets': 'No wickets fell.',
                'match_situation': 'Completed match — India won by 6 run(s).',
                'highlights': ['India scored 6 off 1 ball.', 'Australia did not score.', 'India won by 6 runs.'],
            }),
        ]

        self._auth_as(self.fan_token)
        ask_res = self.api_client.post(
            reverse('match-ask', kwargs={'match_id': self.match.id}),
            {'question': 'Who won the completed match?'},
            format='json',
        )
        self.assertEqual(ask_res.status_code, status.HTTP_200_OK)
        self.assertIn('India won', ask_res.data['answer'])
        ask_prompt = json.loads(mock_urlopen.call_args_list[0][0][0].data.decode('utf-8'))['contents'][0]['parts'][0]['text']
        self.assertIn('India won by 6 run(s)', ask_prompt)

        sum_res = self.api_client.get(self.summary_url)
        self.assertEqual(sum_res.status_code, status.HTTP_200_OK)
        self.assertTrue(sum_res.data['available'])
        self.assertIn('Completed match', sum_res.data['summary']['match_situation'])

    @override_settings(GEMINI_API_KEY='test-gemini-key')
    @patch('ai_services.client.urllib.request.urlopen')
    def test_ask_playing_xi_batting_bowling_stats_followups_and_match_isolation(self, mock_urlopen):
        # Configure confirmed Playing XI (team_a) and predicted lineup (team_b) on match 1
        self.match.lineups = {
            'team_a': {
                'status': 'confirmed',
                'playing_xi': [
                    {'name': 'Rohit Sharma', 'role': 'Batter', 'is_captain': True},
                    {'name': 'KL Rahul', 'role': 'Wicketkeeper', 'is_wicketkeeper': True},
                    {'name': 'Virat Kohli', 'role': 'Batter'},
                ],
                'substitutes': [{'name': 'Shubman Gill', 'role': 'Batter'}],
            },
            'team_b': {
                'status': 'predicted',
                'playing_xi': ['Pat Cummins', 'Mitchell Starc'],
            },
        }
        self.match.save(update_fields=['lineups'])

        with override_settings(GEMINI_API_KEY=''):
            self._post_ball({'runs': 4, 'batsman': 'Rohit Sharma', 'bowler': 'Mitchell Starc'})
            self._post_ball({'runs': 6, 'batsman': 'Rohit Sharma', 'bowler': 'Mitchell Starc'})
            self._post_ball({'runs': 0, 'batsman': 'Rohit Sharma', 'bowler': 'Mitchell Starc', 'is_wicket': True, 'wicket_details': {'kind': 'bowled', 'batsman': 'Rohit Sharma'}})

        # Separate isolated Match B without lineups or deliveries
        match_b = Match.objects.create(
            team_a='England',
            team_b='Pakistan',
            status=Match.Status.UPCOMING,
            venue='Lords',
            start_time=self.match.start_time,
        )

        mock_urlopen.side_effect = [
            _gemini_text_response({'answer': 'Confirmed India Playing XI includes Rohit Sharma (c), KL Rahul (wk), Virat Kohli. Sub: Shubman Gill.'}),
            _gemini_text_response({'answer': 'Rohit Sharma scored 10 runs off 3 balls (SR 333.33, 1 four, 1 six). Mitchell Starc: 0.3-0-10-1 (Econ 20.0).'}),
            _gemini_text_response({'answer': 'In the follow-up, Rohit Sharma hit 1 six and 1 four before being bowled.'}),
            _gemini_text_response({'answer': 'Official Playing XI / lineup data has not been provided by the match data source for England vs Pakistan.'}),
        ]

        self._auth_as(self.fan_token)
        ask_url_a = reverse('match-ask', kwargs={'match_id': self.match.id})
        ask_url_b = reverse('match-ask', kwargs={'match_id': match_b.id})

        # 1. Informal Playing XI question on Match A
        res1 = self.api_client.post(
            ask_url_a,
            {'question': 'What is the 11 of India in this match?'},
            format='json',
        )
        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertIn('Rohit Sharma', res1.data['answer'])
        prompt1 = json.loads(mock_urlopen.call_args_list[0][0][0].data.decode('utf-8'))['contents'][0]['parts'][0]['text']
        self.assertIn('confirmed_playing_xi', prompt1)
        self.assertIn('KL Rahul', prompt1)
        self.assertIn('Shubman Gill', prompt1)
        self.assertIn('"lineup_status": "predicted"', prompt1)

        # 2. Batting & Bowling statistics in Match A prompt
        res2 = self.api_client.post(
            ask_url_a,
            {'question': 'Who is top scorer, their strike rate, and best bowling figures?'},
            format='json',
        )
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        prompt2 = json.loads(mock_urlopen.call_args_list[1][0][0].data.decode('utf-8'))['contents'][0]['parts'][0]['text']
        self.assertIn('"strike_rate": 333.33', prompt2)
        self.assertIn('"economy": 20.0', prompt2)
        self.assertIn('"fours": 1', prompt2)

        # 3. Follow-up question includes prior history
        res3 = self.api_client.post(
            ask_url_a,
            {
                'question': 'How did he get out?',
                'history': [
                    {
                        'question': 'Who is top scorer, their strike rate, and best bowling figures?',
                        'answer': res2.data['answer'],
                    }
                ],
            },
            format='json',
        )
        self.assertEqual(res3.status_code, status.HTTP_200_OK)
        prompt3 = json.loads(mock_urlopen.call_args_list[2][0][0].data.decode('utf-8'))['contents'][0]['parts'][0]['text']
        self.assertIn('Conversation History for this Match', prompt3)
        self.assertIn('How did he get out?', prompt3)

        # 4. Match ID isolation & missing lineup info on Match B
        res4 = self.api_client.post(
            ask_url_b,
            {'question': 'What is the 11 of England?'},
            format='json',
        )
        self.assertEqual(res4.status_code, status.HTTP_200_OK)
        prompt4 = json.loads(mock_urlopen.call_args_list[3][0][0].data.decode('utf-8'))['contents'][0]['parts'][0]['text']
        self.assertIn('England vs Pakistan', prompt4)
        self.assertNotIn('Rohit Sharma', prompt4)
        self.assertIn('"lineup_status": "unavailable"', prompt4)

    @override_settings(GEMINI_API_KEY='test-gemini-key')
    @patch('ai_services.ask.get_real_match_detail')
    @patch('ai_services.client.urllib.request.urlopen')
    def test_real_sportscore_match_ask_endpoint_and_failure_handling(self, mock_urlopen, mock_get_real):
        mock_get_real.return_value = {
            'provider': 'SportScore',
            'attribution': 'Powered by SportScore',
            'match': {
                'slug': 'england-vs-south-africa',
                'home': 'England',
                'away': 'South Africa',
                'status': 'completed',
                'status_text': 'Finished',
                'result_text': 'South Africa won by 5 wickets',
                'winner': 'South Africa',
                'competition': 'Test Series',
                'venue': 'Lords',
                'venue_city': 'London',
                'time': '2026-12-27T10:00:00Z',
                'lineups': None,
                'home_innings': [{'runs': 247, 'wickets': 10, 'overs': '75.4'}],
                'away_innings': [{'runs': 259, 'wickets': 8, 'overs': '57.5'}],
                'scorecard': {
                    'innings': [
                        {
                            'inning': 1,
                            'batting_runs': 247,
                            'extras': 10,
                            'batting': [{'name': 'Joe Root', 'runs': 82, 'balls': 120, 'fours': 9, 'sixes': 0, 'sr': '68.33', 'out': True, 'dismissal': 'b Rabada'}],
                            'bowling': [{'name': 'Kagiso Rabada', 'overs': '20', 'maidens': 4, 'runs': 52, 'wickets': 5, 'econ': '2.60'}],
                        }
                    ]
                },
                'balls': [],
            },
        }
        mock_urlopen.return_value = _gemini_text_response({
            'answer': '- Joe Root top-scored with 82 (SR 68.33).\n- Official Playing XI was not provided by SportScore.'
        })

        self._auth_as(self.fan_token)
        url = reverse('real-match-ask', kwargs={'slug': 'england-vs-south-africa'})
        res = self.api_client.post(
            url,
            {'question': 'What is the 11 of England and who took most wickets?'},
            format='json',
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn('Joe Root', res.data['answer'])
        prompt = json.loads(mock_urlopen.call_args[0][0].data.decode('utf-8'))['contents'][0]['parts'][0]['text']
        self.assertIn('Kagiso Rabada', prompt)
        self.assertIn('"lineup_status": "unavailable"', prompt)

        # Gemini HTTP error handling returns clean 503
        mock_urlopen.side_effect = OSError('Network failure')
        fail_res = self.api_client.post(url, {'question': 'Top scorer?'}, format='json')
        self.assertEqual(fail_res.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
