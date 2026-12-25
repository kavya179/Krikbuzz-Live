"""
WebSocket URL patterns for chat app.
"""

from django.urls import re_path

from chat.consumers import MatchChatConsumer

websocket_urlpatterns = [
    re_path(r'^ws/chat/(?P<match_id>[\w-]+)/$', MatchChatConsumer.as_asgi()),
]
