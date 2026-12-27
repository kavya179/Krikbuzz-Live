"""
Top-level WebSocket URL routing for Krikbuzz Live.
"""

from chat.routing import websocket_urlpatterns as chat_websocket_urlpatterns
from matches.routing import websocket_urlpatterns as matches_websocket_urlpatterns

websocket_urlpatterns = [
    *matches_websocket_urlpatterns,
    *chat_websocket_urlpatterns,
]
