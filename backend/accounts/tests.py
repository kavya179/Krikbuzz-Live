"""
Automated tests for accounts authentication, JWT tokens, and role protection.
"""

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIRequestFactory, APITestCase

from accounts.permissions import IsAdminRole, IsFanOrAdmin

User = get_user_model()


class AuthenticationTests(APITestCase):
    """Test suite for signup, login, profile access, JWT auth, and role protection."""

    def setUp(self):
        self.signup_url = reverse('auth-signup')
        self.login_url = reverse('auth-login')
        self.me_url = reverse('auth-me')
        self.refresh_url = reverse('token-refresh')
        self.valid_password = 'CricketFan#2026'

    def test_signup_creates_hashed_fan_user_and_returns_valid_token(self):
        payload = {
            'name': 'Virat Fan',
            'email': 'Fan@Example.com',
            'password': self.valid_password,
        }
        response = self.client.post(self.signup_url, payload, format='json')

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertEqual(response.data['user']['email'], 'fan@example.com')
        self.assertEqual(response.data['user']['name'], 'Virat Fan')
        self.assertEqual(response.data['user']['role'], User.Role.FAN)
        self.assertNotIn('password', response.data['user'])

        user = User.objects.get(email='fan@example.com')
        self.assertNotEqual(user.password, self.valid_password)
        self.assertTrue(user.check_password(self.valid_password))
        self.assertEqual(user.role, User.Role.FAN)

        # Verify the returned JWT access token authenticates /api/auth/me/
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        me_response = self.client.get(self.me_url)
        self.assertEqual(me_response.status_code, status.HTTP_200_OK)
        self.assertEqual(me_response.data['email'], 'fan@example.com')
        self.assertEqual(me_response.data['role'], User.Role.FAN)

    def test_signup_rejects_duplicate_email_case_insensitively(self):
        User.objects.create_user(
            email='fan@example.com',
            name='Existing Fan',
            password=self.valid_password,
        )

        response = self.client.post(
            self.signup_url,
            {
                'name': 'Another Fan',
                'email': 'FAN@example.com',
                'password': self.valid_password,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('email', response.data)

    def test_signup_rejects_missing_fields(self):
        response = self.client.post(
            self.signup_url,
            {'email': 'missing@example.com'},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('name', response.data)
        self.assertIn('password', response.data)

    def test_signup_rejects_weak_password(self):
        response = self.client.post(
            self.signup_url,
            {
                'name': 'Test Fan',
                'email': 'weak@example.com',
                'password': '123',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password', response.data)

    def test_login_returns_tokens_and_user_details(self):
        User.objects.create_user(
            email='player@example.com',
            name='Rohit Fan',
            password=self.valid_password,
        )

        response = self.client.post(
            self.login_url,
            {
                'email': 'Player@Example.com',
                'password': self.valid_password,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertEqual(response.data['user']['email'], 'player@example.com')
        self.assertEqual(response.data['user']['name'], 'Rohit Fan')
        self.assertEqual(response.data['user']['role'], User.Role.FAN)

        # Verify refresh token produces a new valid access token
        refresh_res = self.client.post(
            self.refresh_url,
            {'refresh': response.data['refresh']},
            format='json',
        )
        self.assertEqual(refresh_res.status_code, status.HTTP_200_OK)
        self.assertIn('access', refresh_res.data)

    def test_login_rejects_invalid_password(self):
        User.objects.create_user(
            email='player@example.com',
            name='Rohit Fan',
            password=self.valid_password,
        )

        response = self.client.post(
            self.login_url,
            {
                'email': 'player@example.com',
                'password': 'WrongPassword#99',
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_login_rejects_missing_fields(self):
        response = self.client.post(self.login_url, {'email': 'a@b.com'}, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn('password', response.data)

    def test_me_requires_valid_jwt_token(self):
        unauth_response = self.client.get(self.me_url)
        self.assertEqual(unauth_response.status_code, status.HTTP_401_UNAUTHORIZED)

        self.client.credentials(HTTP_AUTHORIZATION='Bearer invalid.jwt.token')
        invalid_response = self.client.get(self.me_url)
        self.assertEqual(invalid_response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_signup_cannot_self_assign_admin_role(self):
        response = self.client.post(
            self.signup_url,
            {
                'name': 'Escalation Attempt',
                'email': 'attacker@example.com',
                'password': self.valid_password,
                'role': User.Role.ADMIN,
                'is_staff': True,
                'is_superuser': True,
            },
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data['user']['role'], User.Role.FAN)

        user = User.objects.get(email='attacker@example.com')
        self.assertEqual(user.role, User.Role.FAN)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_profile_update_cannot_escalate_role_to_admin(self):
        user = User.objects.create_user(
            email='fan2@example.com',
            name='Fan Two',
            password=self.valid_password,
        )
        login_res = self.client.post(
            self.login_url,
            {'email': 'fan2@example.com', 'password': self.valid_password},
            format='json',
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {login_res.data['access']}")

        patch_res = self.client.patch(
            self.me_url,
            {'name': 'Fan Two Updated', 'role': User.Role.ADMIN},
            format='json',
        )

        self.assertEqual(patch_res.status_code, status.HTTP_200_OK)
        self.assertEqual(patch_res.data['name'], 'Fan Two Updated')
        self.assertEqual(patch_res.data['role'], User.Role.FAN)

        user.refresh_from_db()
        self.assertEqual(user.role, User.Role.FAN)

    def test_role_permission_classes_enforce_admin_access(self):
        factory = APIRequestFactory()
        fan_user = User.objects.create_user(
            email='regular@example.com',
            name='Regular Fan',
            password=self.valid_password,
        )
        admin_user = User.objects.create_superuser(
            email='admin@example.com',
            name='Admin User',
            password=self.valid_password,
        )

        admin_perm = IsAdminRole()
        fan_or_admin_perm = IsFanOrAdmin()

        fan_request = factory.get('/api/auth/me/')
        fan_request.user = fan_user
        self.assertFalse(admin_perm.has_permission(fan_request, None))
        self.assertTrue(fan_or_admin_perm.has_permission(fan_request, None))

        admin_request = factory.get('/api/auth/me/')
        admin_request.user = admin_user
        self.assertTrue(admin_perm.has_permission(admin_request, None))
        self.assertTrue(fan_or_admin_perm.has_permission(admin_request, None))

    def test_cors_allows_react_frontend_origin(self):
        User.objects.create_user(
            email='cors@example.com',
            name='CORS Fan',
            password=self.valid_password,
        )
        response = self.client.post(
            self.login_url,
            {'email': 'cors@example.com', 'password': self.valid_password},
            format='json',
            HTTP_ORIGIN='http://localhost:5173',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response['Access-Control-Allow-Origin'], 'http://localhost:5173')
