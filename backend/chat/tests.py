"""
Automated tests for Phase 6 Fan Chat, Rate Limiting, Gemini Moderation, and WebSocket Broadcasting.
"""

from datetime import timedelta
import io
import json
import urllib.error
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

from chat.models import ChatMessage
from config.asgi import application
from matches.models import Match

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


def _gemini_json_response(allowed: bool, reason: str = ''):
    return _FakeHttpResponse({
        'candidates': [
            {
                'content': {
                    'parts': [
                        {'text': json.dumps({'allowed': allowed, 'reason': reason})}
                    ]
                }
            }
        ]
    })


@override_settings(
    CHANNEL_LAYERS=IN_MEMORY_CHANNEL_LAYERS,
    GEMINI_API_KEY='super-secret-gemini-test-key',
    GEMINI_MODEL='gemini-2.5-flash',
)
class FanChatAndModerationTests(TransactionTestCase):
    """Tests for fan chat persistence, rate limits, Gemini moderation, and WS broadcast."""

    def setUp(self):
        self.api_client = APIClient()
        self.password = 'CricketChat#2026'
        self.admin_user = User.objects.create_superuser(
            email='chat-admin@krikbuzz.live',
            name='Chat Admin',
            password=self.password,
        )
        self.fan_user = User.objects.create_user(
            email='chat-fan@krikbuzz.live',
            name='Chat Fan',
            password=self.password,
        )
        self.admin_token = str(RefreshToken.for_user(self.admin_user).access_token)
        self.fan_token = str(RefreshToken.for_user(self.fan_user).access_token)

        self.match = Match.objects.create(
            team_a='India',
            team_b='Australia',
            status=Match.Status.LIVE,
            venue='MCG',
            start_time=timezone.now() + timedelta(hours=1),
        )
        self.chat_url = reverse('match-chat', kwargs={'match_id': self.match.id})

    async def asyncTearDown(self):
        await database_sync_to_async(connections.close_all)()
        await super().asyncTearDown()

    def _auth_as(self, token=None):
        if token:
            self.api_client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
        else:
            self.api_client.credentials()

    def _post_chat(self, payload, url=None):
        return self.api_client.post(url or self.chat_url, payload, format='json')

    def _get_chat(self, url=None):
        return self.api_client.get(url or self.chat_url)

    def test_chat_requires_authenticated_fan_and_valid_match_and_text(self):
        # Unauthenticated -> 401
        self._auth_as(None)
        self.assertEqual(
            self._post_chat({'text': 'Go India!'}).status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        # Admin user -> 403 (fan role required)
        self._auth_as(self.admin_token)
        self.assertEqual(
            self._post_chat({'text': 'Go India!'}).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Invalid match -> 404
        self._auth_as(self.fan_token)
        missing_url = reverse('match-chat', kwargs={'match_id': 999999})
        self.assertEqual(
            self._post_chat({'text': 'Hello'}, url=missing_url).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self._get_chat(url=missing_url).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Empty / whitespace / missing / excessive length -> 400
        self.assertEqual(self._post_chat({}).status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            self._post_chat({'text': '   '}).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self._post_chat({'text': 'a' * (ChatMessage.MAX_TEXT_LENGTH + 1)}).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    @patch('ai_services.moderation.urllib.request.urlopen')
    async def test_approved_message_persists_and_broadcasts_via_chat_websocket(self, mock_urlopen):
        mock_urlopen.return_value = _gemini_json_response(True, 'Sports banter')

        ws = WebsocketCommunicator(
            application,
            f'/ws/chat/{self.match.id}/?token={self.fan_token}',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        connected, _ = await ws.connect()
        self.assertTrue(connected)

        self._auth_as(self.fan_token)
        res = await database_sync_to_async(self._post_chat)({'text': 'What a cover drive!'})
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertEqual(res.data['text'], 'What a cover drive!')
        self.assertEqual(res.data['user']['name'], 'Chat Fan')
        self.assertIn('created_at', res.data)

        # Persisted in PostgreSQL
        count = await database_sync_to_async(
            ChatMessage.objects.filter(match=self.match, user=self.fan_user).count
        )()
        self.assertEqual(count, 1)

        # Public GET returns persisted message
        self._auth_as(None)
        history_res = await database_sync_to_async(self._get_chat)()
        self.assertEqual(history_res.status_code, status.HTTP_200_OK)
        self.assertEqual(len(history_res.data), 1)
        self.assertEqual(history_res.data[0]['text'], 'What a cover drive!')

        # Broadcasted through existing /ws/chat/{match_id}/ WebSocket
        ws_msg = await ws.receive_json_from()
        self.assertEqual(ws_msg['type'], 'chat_message')
        self.assertEqual(ws_msg['id'], res.data['id'])
        self.assertEqual(ws_msg['text'], 'What a cover drive!')
        self.assertEqual(ws_msg['user']['id'], self.fan_user.id)

        # Ensure Gemini request used header for API key, not URL query param
        called_req = mock_urlopen.call_args[0][0]
        self.assertNotIn('super-secret-gemini-test-key', called_req.full_url)
        self.assertEqual(
            called_req.get_header('X-goog-api-key'),
            'super-secret-gemini-test-key',
        )

        await ws.disconnect()

    @patch('ai_services.moderation.urllib.request.urlopen')
    async def test_abusive_message_rejected_with_422_and_not_persisted_or_broadcast(self, mock_urlopen):
        mock_urlopen.return_value = _gemini_json_response(False, 'Harassment and slurs')

        ws = WebsocketCommunicator(
            application,
            f'/ws/chat/{self.match.id}/?token={self.fan_token}',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        self.assertTrue((await ws.connect())[0])

        self._auth_as(self.fan_token)
        res = await database_sync_to_async(self._post_chat)({'text': 'abusive toxic attack'})
        self.assertEqual(res.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
        self.assertIn('detail', res.data)
        self.assertEqual(res.data['reason'], 'Harassment and slurs')

        count = await database_sync_to_async(ChatMessage.objects.count)()
        self.assertEqual(count, 0)
        self.assertTrue(await ws.receive_nothing())

        # Also check Gemini safety blockReason path -> 422
        mock_urlopen.return_value = _FakeHttpResponse({'promptFeedback': {'blockReason': 'SAFETY'}})
        res_safety = await database_sync_to_async(self._post_chat)({'text': 'unsafe content'})
        self.assertEqual(res_safety.status_code, status.HTTP_422_UNPROCESSABLE_ENTITY)
        self.assertEqual(await database_sync_to_async(ChatMessage.objects.count)(), 0)

        await ws.disconnect()

    @patch('ai_services.moderation.urllib.request.urlopen')
    def test_rate_limit_allows_5_messages_per_10_seconds_and_rejects_6th(self, mock_urlopen):
        mock_urlopen.side_effect = [
            _gemini_json_response(True, 'ok') for _ in range(6)
        ]
        self._auth_as(self.fan_token)

        for idx in range(5):
            res = self._post_chat({'text': f'Cheer #{idx + 1}'})
            self.assertEqual(res.status_code, status.HTTP_201_CREATED)

        # 6th message within 10s -> 429 Too Many Requests without calling Gemini
        blocked = self._post_chat({'text': 'Cheer #6'})
        self.assertEqual(blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertEqual(ChatMessage.objects.filter(user=self.fan_user).count(), 5)
        self.assertEqual(mock_urlopen.call_count, 5)

        # Once messages are older than 10 seconds, user can send again
        old_time = timezone.now() - timedelta(seconds=11)
        ChatMessage.objects.filter(user=self.fan_user).update(created_at=old_time)

        allowed_again = self._post_chat({'text': 'Cheer after cooldown'})
        self.assertEqual(allowed_again.status_code, status.HTTP_201_CREATED)

    @patch('ai_services.moderation.urllib.request.urlopen')
    def test_gemini_unavailable_fails_safely_without_exposing_key(self, mock_urlopen):
        self._auth_as(self.fan_token)

        # 1. Network error
        mock_urlopen.side_effect = urllib.error.URLError('connection refused')
        res_net = self._post_chat({'text': 'Nice bowling'})
        self.assertEqual(res_net.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertNotIn('super-secret-gemini-test-key', json.dumps(res_net.data))
        self.assertEqual(ChatMessage.objects.count(), 0)

        # 2. Upstream HTTP 500 error
        mock_urlopen.side_effect = urllib.error.HTTPError(
            url='https://example.com',
            code=500,
            msg='Server Error',
            hdrs=None,
            fp=io.BytesIO(b'upstream failure'),
        )
        res_http = self._post_chat({'text': 'Nice bowling'})
        self.assertEqual(res_http.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(ChatMessage.objects.count(), 0)

        # 3. Malformed response
        mock_urlopen.side_effect = None
        mock_urlopen.return_value = _FakeHttpResponse({'unexpected': 'shape'})
        res_bad = self._post_chat({'text': 'Nice bowling'})
        self.assertEqual(res_bad.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(ChatMessage.objects.count(), 0)

        # 4. Missing GEMINI_API_KEY
        with override_settings(GEMINI_API_KEY=''):
            res_missing_key = self._post_chat({'text': 'Nice bowling'})
            self.assertEqual(res_missing_key.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
            self.assertEqual(ChatMessage.objects.count(), 0)

    async def test_chat_ws_rejects_anonymous_invalid_tokens_and_invalid_matches(self):
        # Anonymous connection rejected
        anon_ws = WebsocketCommunicator(
            application,
            f'/ws/chat/{self.match.id}/',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        connected, close_code = await anon_ws.connect()
        self.assertFalse(connected)
        self.assertEqual(close_code, 4401)

        # Invalid token rejected
        bad_token_ws = WebsocketCommunicator(
            application,
            f'/ws/chat/{self.match.id}/?token=not-a-valid-jwt',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        connected, close_code = await bad_token_ws.connect()
        self.assertFalse(connected)
        self.assertEqual(close_code, 4401)

        # Inactive user rejected
        inactive_user = await database_sync_to_async(User.objects.create_user)(
            email='inactive-fan@krikbuzz.live',
            name='Inactive Fan',
            password=self.password,
            is_active=False,
        )
        inactive_token = str(RefreshToken.for_user(inactive_user).access_token)
        inactive_ws = WebsocketCommunicator(
            application,
            f'/ws/chat/{self.match.id}/?token={inactive_token}',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        connected, close_code = await inactive_ws.connect()
        self.assertFalse(connected)
        self.assertEqual(close_code, 4401)

        # Non-numeric match ID rejected
        bad_match_ws = WebsocketCommunicator(
            application,
            f'/ws/chat/invalid-id/?token={self.fan_token}',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        connected, close_code = await bad_match_ws.connect()
        self.assertFalse(connected)
        self.assertEqual(close_code, 4400)

        # Non-existent match ID rejected
        missing_match_ws = WebsocketCommunicator(
            application,
            f'/ws/chat/999999/?token={self.fan_token}',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        connected, close_code = await missing_match_ws.connect()
        self.assertFalse(connected)
        self.assertEqual(close_code, 4404)

    @patch('ai_services.moderation.urllib.request.urlopen')
    async def test_chat_ws_blocks_direct_publishing_and_broadcasts_rest_messages_only(
        self, mock_urlopen
    ):
        mock_urlopen.return_value = _gemini_json_response(True, 'Approved cheer')

        fan_ws = WebsocketCommunicator(
            application,
            f'/ws/chat/{self.match.id}/?token={self.fan_token}',
            headers=[(b'origin', b'http://localhost:5173')],
        )
        admin_ws = WebsocketCommunicator(
            application,
            f'/ws/chat/{self.match.id}/',
            headers=[
                (b'origin', b'http://localhost:5173'),
                (b'authorization', f'Bearer {self.admin_token}'.encode('utf-8')),
            ],
        )
        self.assertTrue((await fan_ws.connect())[0])
        self.assertTrue((await admin_ws.connect())[0])

        # Direct WebSocket chat publishing is rejected and never persisted or broadcast
        await fan_ws.send_json_to({'message': 'Bypass moderation and rate limit!'})
        ws_err = await fan_ws.receive_json_from()
        self.assertEqual(ws_err['type'], 'error')
        self.assertEqual(ws_err['code'], 'forbidden_action')
        self.assertTrue(await admin_ws.receive_nothing())
        self.assertEqual(await database_sync_to_async(ChatMessage.objects.count)(), 0)
        self.assertEqual(mock_urlopen.call_count, 0)

        # Ping still returns pong
        await fan_ws.send_json_to({'type': 'ping'})
        self.assertEqual(await fan_ws.receive_json_from(), {'type': 'pong'})

        # REST-created moderated message persists and broadcasts to both authorized WS clients
        self._auth_as(self.fan_token)
        rest_res = await database_sync_to_async(self._post_chat)({'text': 'Great yorker!'})
        self.assertEqual(rest_res.status_code, status.HTTP_201_CREATED)

        fan_broadcast = await fan_ws.receive_json_from()
        admin_broadcast = await admin_ws.receive_json_from()
        self.assertEqual(fan_broadcast['type'], 'chat_message')
        self.assertEqual(fan_broadcast['text'], 'Great yorker!')
        self.assertEqual(admin_broadcast['id'], rest_res.data['id'])
        self.assertEqual(admin_broadcast['text'], 'Great yorker!')

        await fan_ws.disconnect()
        await admin_ws.disconnect()
