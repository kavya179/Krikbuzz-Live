"""
Tests for SportScore cricket API backend integration, caching, normalization, and error handling.
"""

from io import BytesIO
import json
import urllib.error
from unittest.mock import patch

from django.core.cache import cache
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from matches.sportscore import SPORTSCORE_USER_AGENT


class _FakeUrlResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode('utf-8')

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class SportScoreIntegrationTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.real_list_url = reverse('real-match-list')

    def test_real_match_list_uses_user_agent_caches_60s_and_merges_live_and_fixtures(self):
        live_payload = {
            'sport': 'cricket',
            'date': '2026-12-27',
            'matches': [
                {
                    'home': 'Australia',
                    'away': 'New Zealand',
                    'home_score_text': '228/10',
                    'away_score_text': '109/3',
                    'status': 'live',
                    'status_text': 'End of day',
                    'time': '2026-12-25T23:30:00+00:00',
                    'competition': 'Test Series Australia vs New Zealand',
                    'url': '/cricket/match/australia-vs-new-zealand/',
                    'home_innings': [{'runs': 228, 'wickets': 10, 'overs': '75.4', 'super_over': False}],
                    'away_innings': [{'runs': 109, 'wickets': 3, 'overs': '45', 'super_over': False}],
                    'result_text': '',
                    'winner': '',
                    'coverage_mlive': True,
                }
            ],
        }
        fixtures_payload = {
            'sport': 'cricket',
            'date': '2026-12-27',
            'matches': [
                live_payload['matches'][0],
                {
                    'home': 'Central Stags',
                    'away': 'Wellington Firebirds',
                    'home_score_text': '194/6',
                    'away_score_text': '67/10',
                    'status': 'finished',
                    'status_text': 'Finished',
                    'time': '2026-12-27T02:45:00+00:00',
                    'competition': 'Super Smash',
                    'url': '/cricket/match/wellington-firebirds-vs-central-stags/',
                    'home_innings': [{'runs': 194, 'wickets': 6, 'overs': '20', 'super_over': False}],
                    'away_innings': [{'runs': 67, 'wickets': 10, 'overs': '12.4', 'super_over': False}],
                    'result_text': 'Central Stags won by 127 runs',
                    'winner': 'home',
                    'coverage_mlive': True,
                },
            ],
        }

        seen_requests = []

        def fake_urlopen(request, timeout=8):
            seen_requests.append((request.full_url, request.get_header('User-agent')))
            if '/cricket/live/' in request.full_url:
                return _FakeUrlResponse(live_payload)
            return _FakeUrlResponse(fixtures_payload)

        with patch('urllib.request.urlopen', side_effect=fake_urlopen):
            res1 = self.client.get(self.real_list_url)
            res2 = self.client.get(self.real_list_url)

        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        # Only 2 HTTP calls total (live + fixtures) on res1; res2 served from 60s Django cache
        self.assertEqual(len(seen_requests), 2)
        self.assertTrue(all(ua == SPORTSCORE_USER_AGENT for _, ua in seen_requests))

        self.assertEqual(res1.data['attribution'], 'Powered by SportScore')
        self.assertEqual(res1.data['count'], 2)
        slugs = [m['slug'] for m in res1.data['matches']]
        self.assertEqual(slugs, ['australia-vs-new-zealand', 'wellington-firebirds-vs-central-stags'])
        self.assertEqual(res1.data['matches'][0]['status'], 'live')
        self.assertEqual(res1.data['matches'][1]['status'], 'completed')
        self.assertEqual(res1.data['matches'][1]['result_text'], 'Central Stags won by 127 runs')

    def test_real_match_list_validates_query_params(self):
        bad_date = self.client.get(f'{self.real_list_url}?date=27-12-2026')
        self.assertEqual(bad_date.status_code, status.HTTP_400_BAD_REQUEST)

        bad_status = self.client.get(f'{self.real_list_url}?status=invalid')
        self.assertEqual(bad_status.status_code, status.HTTP_400_BAD_REQUEST)

    def test_real_match_detail_preserves_provider_data_without_fabricating_balls(self):
        detail_no_balls = {
            'sport': 'cricket',
            'match': {
                'home': 'Australia',
                'away': 'New Zealand',
                'home_score_text': '228/10',
                'away_score_text': '109/3',
                'status': 'live',
                'status_text': 'End of day',
                'time': '2026-12-25T23:30:00+00:00',
                'competition': 'Test Series Australia vs New Zealand',
                'url': '/cricket/match/australia-vs-new-zealand/',
                'venue': 'Melbourne Cricket Ground (MCG)',
                'venue_city': 'Melbourne',
                'home_innings': [{'runs': 228, 'wickets': 10, 'overs': '75.4', 'super_over': False}],
                'away_innings': [{'runs': 109, 'wickets': 3, 'overs': '45', 'super_over': False}],
                'scorecard': {
                    'innings': [
                        {
                            'inning': 1,
                            'batting_runs': 228,
                            'extras': 21,
                            'batting': [{'name': 'Pat Cummins', 'runs': 58, 'balls': 125}],
                            'bowling': [{'name': 'Rachin Ravindra', 'overs': '9.4', 'runs': 14, 'wickets': 4}],
                        }
                    ]
                },
            },
        }
        detail_with_balls = {
            'sport': 'cricket',
            'match': {
                'home': 'Central Stags',
                'away': 'Wellington Firebirds',
                'home_score_text': '194/6',
                'away_score_text': '67/10',
                'status': 'finished',
                'status_text': 'Finished',
                'url': '/cricket/match/wellington-firebirds-vs-central-stags/',
                'result_text': 'Central Stags won by 127 runs',
                'home_innings': [{'runs': 194, 'wickets': 6, 'overs': '20', 'super_over': False}],
                'away_innings': [{'runs': 67, 'wickets': 10, 'overs': '12.4', 'super_over': False}],
                'cricket_commentary': {
                    'innings': [
                        {
                            'inning': 1,
                            'team': 'home',
                            'overs': [
                                {
                                    'over': 1,
                                    'runs': 5,
                                    'balls': [
                                        {'ball': 1, 'runs': 1, 'extra': ''},
                                        {'ball': 2, 'runs': 4, 'extra': 'LB'},
                                    ],
                                }
                            ],
                        }
                    ]
                },
            },
        }

        url1 = reverse('real-match-detail', kwargs={'slug': 'australia-vs-new-zealand'})
        url2 = reverse('real-match-detail', kwargs={'slug': 'wellington-firebirds-vs-central-stags'})

        with patch('urllib.request.urlopen', return_value=_FakeUrlResponse(detail_no_balls)):
            res1 = self.client.get(url1)

        self.assertEqual(res1.status_code, status.HTTP_200_OK)
        self.assertEqual(res1.data['attribution'], 'Powered by SportScore')
        self.assertTrue(res1.data.get('fetched_at'))
        self.assertFalse(res1.data['match']['has_ball_by_ball'])
        self.assertEqual(res1.data['match']['balls'], [])
        self.assertEqual(res1.data['match']['scorecard']['innings'][0]['batting'][0]['name'], 'Pat Cummins')

        with patch('urllib.request.urlopen', return_value=_FakeUrlResponse(detail_with_balls)):
            res2 = self.client.get(url2)

        self.assertEqual(res2.status_code, status.HTTP_200_OK)
        self.assertTrue(res2.data['match']['has_ball_by_ball'])
        self.assertEqual(len(res2.data['match']['balls']), 2)
        self.assertEqual(res2.data['match']['balls'][1]['extra'], 'LB')

    def test_upstream_failures_return_graceful_503_and_404(self):
        with patch('urllib.request.urlopen', side_effect=urllib.error.URLError('timeout')):
            res_list = self.client.get(self.real_list_url)

        self.assertEqual(res_list.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(res_list.data['attribution'], 'Powered by SportScore')

        http_404 = urllib.error.HTTPError(
            url='https://sportscore.com/api/v1/match/',
            code=404,
            msg='Not Found',
            hdrs={},
            fp=BytesIO(b'{}'),
        )
        detail_url = reverse('real-match-detail', kwargs={'slug': 'missing-match'})
        with patch('urllib.request.urlopen', side_effect=http_404):
            res_detail = self.client.get(detail_url)

        self.assertEqual(res_detail.status_code, status.HTTP_404_NOT_FOUND)

    def test_stale_fallback_unavailable_scores_and_strict_live_filter(self):
        live_payload = {
            'sport': 'cricket',
            'date': '2026-12-27',
            'matches': [
                {
                    'home': 'India',
                    'away': 'Sri Lanka',
                    'home_score_text': '259/6',
                    'away_score_text': '172/6',
                    'status': 'live',
                    'status_text': '1st innings (away)',
                    'url': '/cricket/match/india-vs-sri-lanka/',
                    'home_innings': [{'runs': 259, 'wickets': 6, 'overs': '20', 'super_over': False}],
                    'away_innings': [{'runs': 172, 'wickets': 6, 'overs': '15', 'super_over': False}],
                },
                {
                    'home': 'Western Province',
                    'away': 'Rocks',
                    'home_score_text': '0/0',
                    'away_score_text': '-',
                    'status': 'live',
                    'status_text': 'In progress',
                    'url': '/cricket/match/western-province-vs-rocks/',
                    'home_innings': [{'runs': 0, 'wickets': 0, 'overs': '0'}],
                    'away_innings': [],
                },
                {
                    'home': 'Done Team A',
                    'away': 'Done Team B',
                    'status': 'finished',
                    'url': '/cricket/match/done-a-vs-b/',
                },
            ],
        }

        with patch('urllib.request.urlopen', return_value=_FakeUrlResponse(live_payload)):
            res_live = self.client.get(f'{self.real_list_url}?status=live')

        self.assertEqual(res_live.status_code, status.HTTP_200_OK)
        # Finished match must never appear under status=live
        slugs = [m['slug'] for m in res_live.data['matches']]
        self.assertEqual(slugs, ['india-vs-sri-lanka', 'western-province-vs-rocks'])
        self.assertEqual(res_live.data['matches'][0]['home_innings'][0]['run_rate'], 12.95)
        self.assertEqual(res_live.data['matches'][0]['current_innings']['batting_team'], 'Sri Lanka')
        self.assertTrue(res_live.data['matches'][0]['score_available'])
        self.assertFalse(res_live.data['matches'][1]['score_available'])
        self.assertIsNone(res_live.data['matches'][1]['home_score'])

        # Simulate fresh cache expiry while stale cache still holds last valid response
        cache.delete('sportscore:cricket:live')
        with patch('urllib.request.urlopen', side_effect=TimeoutError('slow upstream')):
            res_stale = self.client.get(f'{self.real_list_url}?status=live')

        self.assertEqual(res_stale.status_code, status.HTTP_200_OK)
        self.assertTrue(res_stale.data['stale'])
        self.assertEqual(len(res_stale.data['matches']), 2)

    def test_rate_limit_429_and_logos_provider_id_stats_mapping(self):
        http_429 = urllib.error.HTTPError(
            url='https://sportscore.com/api/v1/cricket/live/',
            code=429,
            msg='Too Many Requests',
            hdrs={},
            fp=BytesIO(b'{}'),
        )
        with patch('urllib.request.urlopen', side_effect=http_429):
            res_429 = self.client.get(f'{self.real_list_url}?status=live')
        self.assertEqual(res_429.status_code, 429)

        detail_payload = {
            'sport': 'cricket',
            'match': {
                'id': 'dn1m1kcg891xqoe',
                'home': 'Australia',
                'away': 'New Zealand',
                'home_logo': 'https://img.example.com/aus.png',
                'away_logo': 'https://img.example.com/nz.png',
                'status': 'live',
                'url': '/cricket/match/australia-vs-new-zealand/',
                'home_innings': [{'runs': 228, 'wickets': 10, 'overs': '75.4'}],
                'stats': [{'name': 'Run Rate', 'home': '3.02', 'away': '2.42'}],
            },
        }
        url = reverse('real-match-detail', kwargs={'slug': 'australia-vs-new-zealand'})
        with patch('urllib.request.urlopen', return_value=_FakeUrlResponse(detail_payload)):
            res_det = self.client.get(url)
        self.assertEqual(res_det.status_code, status.HTTP_200_OK)
        self.assertEqual(res_det.data['match']['provider_id'], 'dn1m1kcg891xqoe')
        self.assertEqual(res_det.data['match']['home_logo'], 'https://img.example.com/aus.png')
        self.assertEqual(res_det.data['match']['stats'][0]['name'], 'Run Rate')
