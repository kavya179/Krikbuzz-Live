"""
API views for AI services (Ask the Match).
"""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from ai_services.ask import AskMatchServiceUnavailableError, answer_match_question
from ai_services.serializers import AskMatchSerializer
from matches.models import Match


class MatchAskView(APIView):
    """Authenticated endpoint for answering factual questions about a stored match."""

    permission_classes = [IsAuthenticated]

    def post(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)
        serializer = AskMatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        question = serializer.validated_data['question']
        try:
            answer = answer_match_question(match, question)
        except AskMatchServiceUnavailableError:
            return Response(
                {
                    'detail': 'AI match assistant is temporarily unavailable. Please try again later.'
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        return Response({'answer': answer}, status=status.HTTP_200_OK)
