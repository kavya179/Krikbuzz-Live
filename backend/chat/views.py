"""
REST API views for match fan chat with rate limiting, AI moderation, and WebSocket broadcast.
"""

from datetime import timedelta

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsFanRole
from ai_services.moderation import (
    ModerationRejectedError,
    ModerationServiceUnavailableError,
    moderate_chat_message,
)
from chat.models import ChatMessage
from chat.realtime import broadcast_chat_message
from chat.serializers import ChatMessageCreateSerializer, ChatMessageSerializer
from matches.models import Match

CHAT_RATE_LIMIT_MAX_MESSAGES = 5
CHAT_RATE_LIMIT_WINDOW_SECONDS = 10
CHAT_HISTORY_LIMIT = 100


class MatchChatMessageView(APIView):
    """Public chat history (GET) and moderated/rate-limited fan chat submission (POST)."""

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsFanRole()]
        return [AllowAny()]

    def get(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)
        recent_messages = list(
            ChatMessage.objects.select_related('user')
            .filter(match=match)
            .order_by('-created_at', '-id')[:CHAT_HISTORY_LIMIT]
        )
        recent_messages.reverse()
        return Response(
            ChatMessageSerializer(recent_messages, many=True).data,
            status=status.HTTP_200_OK,
        )

    def post(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)

        serializer = ChatMessageCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        text = serializer.validated_data['text']

        window_start = timezone.now() - timedelta(seconds=CHAT_RATE_LIMIT_WINDOW_SECONDS)
        recent_count = ChatMessage.objects.filter(
            user=request.user,
            created_at__gte=window_start,
        ).count()
        if recent_count >= CHAT_RATE_LIMIT_MAX_MESSAGES:
            return Response(
                {
                    'detail': (
                        f'Rate limit exceeded. Maximum {CHAT_RATE_LIMIT_MAX_MESSAGES} '
                        f'messages allowed per {CHAT_RATE_LIMIT_WINDOW_SECONDS} seconds.'
                    )
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        try:
            moderate_chat_message(text)
        except ModerationRejectedError as exc:
            return Response(
                {
                    'detail': 'Message rejected by content moderation.',
                    'reason': exc.reason,
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        except ModerationServiceUnavailableError:
            return Response(
                {
                    'detail': 'Content moderation service is temporarily unavailable. Please try again later.'
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        with transaction.atomic():
            chat_message = ChatMessage.objects.create(
                match=match,
                user=request.user,
                text=text,
            )
            serialized = ChatMessageSerializer(chat_message).data
            ws_payload = {
                'type': 'chat_message',
                **serialized,
            }
            transaction.on_commit(lambda: broadcast_chat_message(match.id, ws_payload))

        return Response(serialized, status=status.HTTP_201_CREATED)
