"""
URL routing for accounts & JWT authentication.
"""

from django.urls import path
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenVerifyView,
)

from accounts.views import LoginView, MeView, SignupView
from config.views import make_placeholder_view

urlpatterns = [
    path(
        '',
        make_placeholder_view('accounts', 'Accounts and JWT auth routes configured.'),
        name='accounts-root',
    ),
    path('signup/', SignupView.as_view(), name='auth-signup'),
    path('signup', SignupView.as_view()),
    path('login/', LoginView.as_view(), name='auth-login'),
    path('login', LoginView.as_view()),
    path('me/', MeView.as_view(), name='auth-me'),
    path('me', MeView.as_view()),
    path('token/', TokenObtainPairView.as_view(), name='token-obtain-pair'),
    path('token/refresh/', TokenRefreshView.as_view(), name='token-refresh'),
    path('token/verify/', TokenVerifyView.as_view(), name='token-verify'),
]
