"""
WebSocket URL patterns for live match streaming.
"""

from django.urls import re_path

from matches.consumers import LiveMatchConsumer

websocket_urlpatterns = [
    re_path(r'^ws/?$', LiveMatchConsumer.as_asgi()),
]
