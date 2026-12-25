"""
Root URL configuration for Krikbuzz Live.
"""

from django.contrib import admin
from django.urls import include, path

from config.views import health_check

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/health/', health_check, name='health-check'),
    path('api/auth/', include('accounts.urls')),
    path('api/matches/', include('matches.urls')),
    path('api/predictions/', include('predictions.urls')),
    path('api/chat/', include('chat.urls')),
    path('api/ai/', include('ai_services.urls')),
]
