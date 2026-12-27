"""
Database models for live match fan chat messages.
"""

from django.conf import settings
from django.db import models

from matches.models import Match


class ChatMessage(models.Model):
    """Persisted fan chat message scoped to a specific match."""

    MAX_TEXT_LENGTH = 500

    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name='chat_messages',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='chat_messages',
    )
    text = models.TextField(max_length=MAX_TEXT_LENGTH)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ('created_at', 'id')
        indexes = [
            models.Index(fields=['user', 'created_at'], name='chat_user_created_idx'),
            models.Index(fields=['match', 'created_at'], name='chat_match_created_idx'),
        ]

    def __str__(self):
        return f'Match {self.match_id} | User {self.user_id}: {self.text[:40]}'
