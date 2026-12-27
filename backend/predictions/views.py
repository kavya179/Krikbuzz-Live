"""
REST API views for over predictions, next-delivery predictions, fan stats, and leaderboards.
"""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsFanRole
from matches.models import Match
from predictions.models import DeliveryPrediction, LeaderboardEntry, Prediction
from predictions.serializers import (
    DeliveryPredictionCreateSerializer,
    DeliveryPredictionSerializer,
    LeaderboardEntrySerializer,
    PredictionCreateSerializer,
    PredictionSerializer,
)
from predictions.services import (
    get_global_leaderboard,
    get_next_delivery_sequence,
    get_user_prediction_stats,
)


class MatchPredictionView(APIView):
    """Authenticated fan endpoints for listing own over predictions and submitting new ones."""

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


class MatchDeliveryPredictionView(APIView):
    """Authenticated fan endpoints for next-delivery prediction game state and submission."""

    permission_classes = [IsFanRole]

    def get(self, request, match_id):
        match = get_object_or_404(
            Match.objects.select_related('current_innings'),
            pk=match_id,
        )
        predictions = (
            DeliveryPrediction.objects.select_related('innings')
            .filter(match=match, user=request.user)
            .order_by('-innings__innings_number', '-target_sequence_number', '-id')
        )

        current_innings = match.current_innings
        available = True
        unavailable_reason = ''
        next_seq = None

        if match.status == Match.Status.COMPLETED:
            available = False
            unavailable_reason = 'This match has ended. New predictions are closed.'
        elif match.is_simulating:
            available = False
            unavailable_reason = 'Simulation is currently in progress.'
        elif current_innings is None:
            available = False
            unavailable_reason = 'No active innings started yet.'
        elif current_innings.wickets >= 10:
            available = False
            unavailable_reason = 'Current innings is completed.'
        else:
            next_seq = get_next_delivery_sequence(current_innings)

        return Response(
            {
                'match_id': match.id,
                'available': available,
                'unavailable_reason': unavailable_reason,
                'innings_id': current_innings.id if current_innings else None,
                'innings_number': current_innings.innings_number if current_innings else None,
                'next_sequence_number': next_seq,
                'summary': get_user_prediction_stats(request.user),
                'match_summary': get_user_prediction_stats(request.user, match=match),
                'predictions': DeliveryPredictionSerializer(predictions, many=True).data,
            },
            status=status.HTTP_200_OK,
        )

    def post(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)
        serializer = DeliveryPredictionCreateSerializer(
            data=request.data,
            context={'match': match, 'request': request},
        )
        serializer.is_valid(raise_exception=True)
        prediction = serializer.save()
        return Response(
            DeliveryPredictionSerializer(prediction).data,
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


class GlobalLeaderboardView(APIView):
    """Public global fan leaderboard across all matches."""

    permission_classes = [AllowAny]

    def get(self, request):
        return Response(
            {'leaderboard': get_global_leaderboard()},
            status=status.HTTP_200_OK,
        )


class MyPredictionSummaryView(APIView):
    """Authenticated fan's overall prediction points, accuracy, and recent history."""

    permission_classes = [IsFanRole]

    def get(self, request):
        delivery_history = (
            DeliveryPrediction.objects.select_related('innings', 'match')
            .filter(user=request.user)
            .order_by('-created_at', '-id')[:20]
        )
        over_history = (
            Prediction.objects.select_related('innings', 'match')
            .filter(user=request.user)
            .order_by('-created_at', '-id')[:20]
        )
        return Response(
            {
                'summary': get_user_prediction_stats(request.user),
                'delivery_predictions': DeliveryPredictionSerializer(delivery_history, many=True).data,
                'over_predictions': PredictionSerializer(over_history, many=True).data,
            },
            status=status.HTTP_200_OK,
        )
