"""
Channel-layer helpers for broadcasting approved chat messages to match chat rooms.
"""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def chat_group_name(match_id) -> str:
    """Return the Channels group name for a match chat room."""
    return f'match_chat_{match_id}'


def broadcast_chat_message(match_id: int, payload: dict) -> None:
    """Broadcast a committed chat message payload to connected chat WebSocket clients."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return

    async_to_sync(channel_layer.group_send)(
        chat_group_name(match_id),
        {
            'type': 'chat_message',
            'payload': payload,
        },
    )
