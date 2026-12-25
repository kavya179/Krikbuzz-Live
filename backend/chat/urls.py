"""
URL routing for chat REST endpoints.
"""

from django.urls import path

from config.views import make_placeholder_view

urlpatterns = [
    path(
        '',
        make_placeholder_view('chat', 'Chat REST and WebSocket foundation ready.'),
        name='chat-root',
    ),
]
