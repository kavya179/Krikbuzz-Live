"""
REST API views for match predictions and match leaderboards.
"""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsFanRole
from matches.models import Match
from predictions.models import LeaderboardEntry, Prediction
from predictions.serializers import (
    LeaderboardEntrySerializer,
    PredictionCreateSerializer,
    PredictionSerializer,
)


class MatchPredictionView(APIView):
    """Authenticated fan endpoints for listing own predictions and submitting new ones."""

    permission_classes = [IsFanRole]

    def get(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)
        predictions = (
            Prediction.objects.select_related('innings')
            .filter(match=match, user=request.user)
            .order_by('innings__innings_number', 'over_number', 'id')
        )
        return Response(
            PredictionSerializer(predictions, many=True).data,
            status=status.HTTP_200_OK,
        )

    def post(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)
        serializer = PredictionCreateSerializer(
            data=request.data,
            context={'match': match, 'request': request},
        )
        serializer.is_valid(raise_exception=True)
        prediction = serializer.save()
        return Response(
            PredictionSerializer(prediction).data,
            status=status.HTTP_201_CREATED,
        )


class MatchLeaderboardView(APIView):
    """Public match leaderboard ranked by total prediction points."""

    permission_classes = [AllowAny]

    def get(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)
        entries = list(
            LeaderboardEntry.objects.select_related('user')
            .filter(match=match)
            .order_by('-total_points', '-exact_hits', 'user_id')
        )
        for index, entry in enumerate(entries, start=1):
            entry.rank = index

        return Response(
            {
                'match_id': match.id,
                'leaderboard': LeaderboardEntrySerializer(entries, many=True).data,
            },
            status=status.HTTP_200_OK,
        )
