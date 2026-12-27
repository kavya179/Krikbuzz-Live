"""
Tests for production security configuration, fail-safe env validation, Redis/in-memory defaults,
and DRF endpoint throttling.
"""

from datetime import timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from matches.models import Match

User = get_user_model()
BACKEND_DIR = Path(__file__).resolve().parent.parent


def _eval_settings_in_subprocess(extra_env: dict[str, str]):
    """Import config.settings in an isolated subprocess with custom environment variables."""
    env = os.environ.copy()
    # Strip .env overrides via explicit env vars while keeping PATH/SYSTEMROOT
    for key in (
        'DJANGO_DEBUG',
        'DJANGO_SECRET_KEY',
        'DJANGO_ALLOWED_HOSTS',
        'CORS_ALLOWED_ORIGINS',
        'CSRF_TRUSTED_ORIGINS',
        'DB_PASSWORD',
        'REDIS_URL',
        'USE_REDIS',
    ):
        env[key] = ''
    env.update(extra_env)

    script = (
        "import importlib, json; "
        "import config.settings as s; "
        "print(json.dumps({"
        "'debug': s.DEBUG, "
        "'allowed_hosts': s.ALLOWED_HOSTS, "
        "'cache_backend': s.CACHES['default']['BACKEND'], "
        "'channel_backend': s.CHANNEL_LAYERS['default']['BACKEND'], "
        "'staticfiles_backend': s.STORAGES['staticfiles']['BACKEND'], "
        "'ssl_redirect': getattr(s, 'SECURE_SSL_REDIRECT', False), "
        "'session_cookie_secure': getattr(s, 'SESSION_COOKIE_SECURE', False), "
        "'csrf_cookie_secure': getattr(s, 'CSRF_COOKIE_SECURE', False), "
        "'hsts_seconds': getattr(s, 'SECURE_HSTS_SECONDS', 0), "
        "'proxy_header': getattr(s, 'SECURE_PROXY_SSL_HEADER', None), "
        "'static_root': str(s.STATIC_ROOT)"
        "}))"
    )
    return subprocess.run(
        [sys.executable, '-c', script],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )


class ProductionSettingsTests(APITestCase):
    """Verify DEBUG defaults, fail-safe production validation, and Redis vs InMemory switching."""

    def test_debug_defaults_false_and_fails_safely_without_required_prod_secrets(self):
        # 1. Missing DJANGO_SECRET_KEY when DEBUG defaults to False -> RuntimeError
        res_missing_secret = _eval_settings_in_subprocess({})
        self.assertNotEqual(res_missing_secret.returncode, 0)
        self.assertIn('DJANGO_SECRET_KEY', res_missing_secret.stderr)

        # 2. Insecure placeholder secret rejected when DEBUG=False
        res_placeholder = _eval_settings_in_subprocess({
            'DJANGO_DEBUG': 'False',
            'DJANGO_SECRET_KEY': 'django-insecure-test-key',
        })
        self.assertNotEqual(res_placeholder.returncode, 0)
        self.assertIn('DJANGO_SECRET_KEY', res_placeholder.stderr)

        # 3. Missing ALLOWED_HOSTS (or wildcard '*') rejected when DEBUG=False
        valid_secret = 'x' * 64
        res_missing_hosts = _eval_settings_in_subprocess({
            'DJANGO_DEBUG': 'False',
            'DJANGO_SECRET_KEY': valid_secret,
            'DJANGO_ALLOWED_HOSTS': '*',
        })
        self.assertNotEqual(res_missing_hosts.returncode, 0)
        self.assertIn('DJANGO_ALLOWED_HOSTS', res_missing_hosts.stderr)

        # 4. Missing DB_PASSWORD rejected when DEBUG=False
        res_missing_db_pw = _eval_settings_in_subprocess({
            'DJANGO_DEBUG': 'False',
            'DJANGO_SECRET_KEY': valid_secret,
            'DJANGO_ALLOWED_HOSTS': 'api.krikbuzz.example',
        })
        self.assertNotEqual(res_missing_db_pw.returncode, 0)
        self.assertIn('DB_PASSWORD', res_missing_db_pw.stderr)

        # 5. Missing REDIS_URL rejected when DEBUG=False
        res_missing_redis = _eval_settings_in_subprocess({
            'DJANGO_DEBUG': 'False',
            'DJANGO_SECRET_KEY': valid_secret,
            'DJANGO_ALLOWED_HOSTS': 'api.krikbuzz.example',
            'DB_PASSWORD': 'strong-pg-password',
        })
        self.assertNotEqual(res_missing_redis.returncode, 0)
        self.assertIn('REDIS_URL', res_missing_redis.stderr)

    def test_valid_production_settings_enable_https_whitenoise_and_redis(self):
        res = _eval_settings_in_subprocess({
            'DJANGO_DEBUG': 'False',
            'DJANGO_SECRET_KEY': 'krikbuzz-prod-secret-' + 'a' * 48,
            'DJANGO_ALLOWED_HOSTS': 'api.krikbuzz.example',
            'CORS_ALLOWED_ORIGINS': 'https://krikbuzz.example',
            'DB_PASSWORD': 'strong-pg-password',
            'REDIS_URL': 'redis://redis.internal:6379/0',
        })
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)

        self.assertFalse(data['debug'])
        self.assertEqual(data['allowed_hosts'], ['api.krikbuzz.example'])
        self.assertEqual(
            data['cache_backend'],
            'django.core.cache.backends.redis.RedisCache',
        )
        self.assertEqual(
            data['channel_backend'],
            'channels_redis.core.RedisChannelLayer',
        )
        self.assertEqual(
            data['staticfiles_backend'],
            'whitenoise.storage.CompressedStaticFilesStorage',
        )
        self.assertTrue(data['ssl_redirect'])
        self.assertTrue(data['session_cookie_secure'])
        self.assertTrue(data['csrf_cookie_secure'])
        self.assertEqual(data['hsts_seconds'], 31536000)
        self.assertEqual(data['proxy_header'], ['HTTP_X_FORWARDED_PROTO', 'https'])
        self.assertTrue(data['static_root'].endswith('staticfiles'))

    def test_local_debug_mode_uses_inmemory_channels_and_locmem_cache_without_redis(self):
        res = _eval_settings_in_subprocess({
            'DJANGO_DEBUG': 'True',
            'USE_REDIS': 'False',
        })
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)

        self.assertTrue(data['debug'])
        self.assertEqual(
            data['cache_backend'],
            'django.core.cache.backends.locmem.LocMemCache',
        )
        self.assertEqual(
            data['channel_backend'],
            'channels.layers.InMemoryChannelLayer',
        )
        self.assertIn('whitenoise.middleware.WhiteNoiseMiddleware', settings.MIDDLEWARE)


class EndpointThrottlingTests(APITestCase):
    """Verify DRF scoped throttling on signup, login, and Ask the Match endpoints."""

    def setUp(self):
        cache.clear()
        self.password = 'CricketThrottle#2026'
        self.signup_url = reverse('auth-signup')
        self.login_url = reverse('auth-login')
        self.user = User.objects.create_user(
            email='throttle-fan@example.com',
            name='Throttle Fan',
            password=self.password,
        )
        self.match = Match.objects.create(
            team_a='India',
            team_b='England',
            status=Match.Status.LIVE,
            venue='Eden Gardens',
            start_time=timezone.now() + timedelta(hours=1),
        )
        self.ask_url = reverse('match-ask', kwargs={'match_id': self.match.id})

    def tearDown(self):
        cache.clear()
        super().tearDown()

    def test_signup_and_login_endpoints_are_throttled(self):
        # Clear throttle cache between endpoints and verify tight test rates
        from accounts.views import LoginView, SignupView
        from rest_framework.throttling import ScopedRateThrottle

        self.assertEqual(SignupView.throttle_scope, 'auth_signup')
        self.assertEqual(LoginView.throttle_scope, 'auth_login')
        self.assertIn(ScopedRateThrottle, SignupView.throttle_classes)
        self.assertIn(ScopedRateThrottle, LoginView.throttle_classes)
        self.assertIn('auth_signup', settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'])
        self.assertIn('auth_login', settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'])

        with patch.dict(
            ScopedRateThrottle.THROTTLE_RATES,
            {'auth_signup': '2/minute', 'auth_login': '2/minute'},
        ):
            for idx in range(2):
                res = self.client.post(
                    self.signup_url,
                    {
                        'name': f'Fan {idx}',
                        'email': f'fan{idx}@example.com',
                        'password': self.password,
                    },
                    format='json',
                )
                self.assertEqual(res.status_code, status.HTTP_201_CREATED)

            blocked_signup = self.client.post(
                self.signup_url,
                {
                    'name': 'Fan Blocked',
                    'email': 'blocked@example.com',
                    'password': self.password,
                },
                format='json',
            )
            self.assertEqual(blocked_signup.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

            cache.clear()
            for _ in range(2):
                res = self.client.post(
                    self.login_url,
                    {'email': 'throttle-fan@example.com', 'password': 'WrongPassword#1'},
                    format='json',
                )
                self.assertEqual(res.status_code, status.HTTP_401_UNAUTHORIZED)

            blocked_login = self.client.post(
                self.login_url,
                {'email': 'throttle-fan@example.com', 'password': self.password},
                format='json',
            )
            self.assertEqual(blocked_login.status_code, status.HTTP_429_TOO_MANY_REQUESTS)

    @patch('ai_services.views.answer_match_question', return_value='India vs England at Eden Gardens.')
    def test_ask_match_endpoint_is_throttled(self, _mock_ask):
        from ai_services.views import MatchAskView
        from rest_framework.throttling import ScopedRateThrottle

        self.assertEqual(MatchAskView.throttle_scope, 'ai_ask')
        self.assertIn(ScopedRateThrottle, MatchAskView.throttle_classes)
        self.assertIn('ai_ask', settings.REST_FRAMEWORK['DEFAULT_THROTTLE_RATES'])

        self.client.force_authenticate(user=self.user)
        with patch.dict(ScopedRateThrottle.THROTTLE_RATES, {'ai_ask': '2/minute'}):
            for _ in range(2):
                res = self.client.post(
                    self.ask_url,
                    {'question': 'Where is the match played?'},
                    format='json',
                )
                self.assertEqual(res.status_code, status.HTTP_200_OK)

            blocked = self.client.post(
                self.ask_url,
                {'question': 'One more question'},
                format='json',
            )
            self.assertEqual(blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
