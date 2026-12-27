"""
API views for match-level AI features (Ask the Match and AI Match Summary).
"""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from ai_services.ask import (
    AskMatchServiceUnavailableError,
    answer_match_question,
    answer_real_match_question,
)
from ai_services.serializers import AskMatchSerializer
from ai_services.summary import MatchSummaryServiceError, get_or_generate_match_summary
from matches.models import Match


class MatchAskView(APIView):
    """Authenticated endpoint for answering factual questions about a stored match."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'ai_ask'

    def post(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)
        serializer = AskMatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        question = serializer.validated_data['question']
        history = serializer.validated_data.get('history') or []
        try:
            answer = answer_match_question(match, question, history=history)
        except AskMatchServiceUnavailableError as exc:
            return Response(
                {
                    'detail': str(exc),
                    'code': exc.code,
                },
                status=exc.http_status,
            )

        return Response({'answer': answer}, status=status.HTTP_200_OK)


class RealMatchAskView(APIView):
    """Authenticated endpoint for asking factual questions about a SportScore match."""

    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'ai_ask'

    def post(self, request, slug):
        serializer = AskMatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        question = serializer.validated_data['question']
        history = serializer.validated_data.get('history') or []
        try:
            answer = answer_real_match_question(slug, question, history=history)
        except AskMatchServiceUnavailableError as exc:
            return Response(
                {
                    'detail': str(exc),
                    'code': exc.code,
                },
                status=exc.http_status,
            )

        return Response({'answer': answer}, status=status.HTTP_200_OK)


class MatchSummaryView(APIView):
    """Cached Gemini AI Match Summary endpoint scoped to a single match."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = 'ai_summary'

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAuthenticated()]
        return [AllowAny()]

    def _handle(self, match_id: int, *, force_refresh: bool):
        match = get_object_or_404(Match, pk=match_id)
        try:
            payload = get_or_generate_match_summary(match, force_refresh=force_refresh)
        except MatchSummaryServiceError as exc:
            return Response(
                {
                    'detail': str(exc),
                    'code': exc.code,
                },
                status=exc.http_status,
            )
        return Response(payload, status=status.HTTP_200_OK)

    def get(self, request, match_id):
        return self._handle(match_id, force_refresh=False)

    def post(self, request, match_id):
        return self._handle(match_id, force_refresh=True)
