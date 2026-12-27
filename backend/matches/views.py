"""
REST API views for Match management, Innings setup, and BallDelivery scoreboard/replay.
"""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from matches.models import BallDelivery, Match
from matches.serializers import (
    BallDeliveryCreateSerializer,
    BallDeliverySerializer,
    InningsCreateSerializer,
    InningsSerializer,
    MatchDetailSerializer,
    MatchListSerializer,
    MatchSimulateSerializer,
    MatchWriteSerializer,
)
from matches.simulation import SimulationConflictError, simulate_match
from matches.sportscore import (
    SPORTSCORE_ATTRIBUTION,
    SportScoreServiceError,
    get_real_match_detail,
    get_real_matches,
    parse_iso_date,
)


class MatchListCreateView(APIView):
    """Public match list (GET) and admin match creation (POST)."""

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAdminRole()]
        return [AllowAny()]

    def get(self, request):
        queryset = (
            Match.objects.select_related('current_innings')
            .prefetch_related('innings')
            .all()
        )
        status_filter = request.query_params.get('status')
        if status_filter:
            valid_statuses = set(Match.Status.values)
            if status_filter not in valid_statuses:
                raise ValidationError(
                    {'status': f'Invalid status. Must be one of: {", ".join(sorted(valid_statuses))}.'}
                )
            queryset = queryset.filter(status=status_filter)

        serializer = MatchListSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    def post(self, request):
        serializer = MatchWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        match = serializer.save()
        return Response(
            MatchDetailSerializer(match).data,
            status=status.HTTP_201_CREATED,
        )


class MatchDetailView(APIView):
    """Public match detail (GET) and admin match update (PATCH)."""

    def get_permissions(self):
        if self.request.method == 'PATCH':
            return [IsAdminRole()]
        return [AllowAny()]

    def _get_match(self, match_id):
        return get_object_or_404(
            Match.objects.select_related('current_innings').prefetch_related('innings'),
            pk=match_id,
        )

    def get(self, request, match_id):
        match = self._get_match(match_id)
        return Response(MatchDetailSerializer(match).data, status=status.HTTP_200_OK)

    def patch(self, request, match_id):
        match = self._get_match(match_id)
        serializer = MatchWriteSerializer(match, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated_match = serializer.save()
        return Response(
            MatchDetailSerializer(updated_match).data,
            status=status.HTTP_200_OK,
        )


class MatchInningsCreateView(APIView):
    """Admin endpoint to create/start an innings for a match."""

    permission_classes = [IsAdminRole]

    def post(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)
        serializer = InningsCreateSerializer(
            data=request.data,
            context={'match': match},
        )
        serializer.is_valid(raise_exception=True)
        innings = serializer.save()
        return Response(InningsSerializer(innings).data, status=status.HTTP_201_CREATED)


class MatchBallsView(APIView):
    """Public ball replay feed (GET) and admin ball delivery recording (POST)."""

    def get_permissions(self):
        if self.request.method == 'POST':
            return [IsAdminRole()]
        return [AllowAny()]

    def get(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)

        since_raw = request.query_params.get('since', '0')
        try:
            since = int(since_raw)
        except (TypeError, ValueError) as exc:
            raise ValidationError({'since': 'since must be a non-negative integer.'}) from exc
        if since < 0:
            raise ValidationError({'since': 'since must be a non-negative integer.'})

        innings_param = request.query_params.get('innings')
        if innings_param is not None:
            try:
                innings_number = int(innings_param)
            except (TypeError, ValueError) as exc:
                raise ValidationError({'innings': 'innings must be a positive integer.'}) from exc
            if innings_number <= 0:
                raise ValidationError({'innings': 'innings must be a positive integer.'})
            deliveries = (
                BallDelivery.objects.select_related('innings')
                .filter(
                    match=match,
                    innings__innings_number=innings_number,
                    sequence_number__gt=since,
                )
                .order_by('sequence_number', 'id')
            )
        else:
            deliveries = (
                BallDelivery.objects.select_related('innings')
                .filter(
                    match=match,
                    match_sequence__gt=since,
                )
                .order_by('match_sequence', 'id')
            )

        return Response(BallDeliverySerializer(deliveries, many=True).data, status=status.HTTP_200_OK)

    def post(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)
        serializer = BallDeliveryCreateSerializer(
            data=request.data,
            context={'match': match},
        )
        serializer.is_valid(raise_exception=True)
        delivery = serializer.save()
        delivery.innings.refresh_from_db()

        return Response(
            {
                'delivery': BallDeliverySerializer(delivery).data,
                'innings': InningsSerializer(delivery.innings).data,
            },
            status=status.HTTP_201_CREATED,
        )


class MatchSimulateView(APIView):
    """Admin endpoint to run a ball-by-ball simulation for a match."""

    permission_classes = [IsAdminRole]

    def post(self, request, match_id):
        match = get_object_or_404(Match, pk=match_id)
        serializer = MatchSimulateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            summary = simulate_match(
                match.id,
                overs_per_innings=serializer.validated_data['overs_per_innings'],
                seed=serializer.validated_data['seed'],
                delay_seconds=serializer.validated_data['delay_seconds'],
            )
        except SimulationConflictError as exc:
            return Response(
                {'detail': str(exc)},
                status=status.HTTP_409_CONFLICT,
            )

        return Response(summary, status=status.HTTP_200_OK)


class RealMatchListView(APIView):
    """Public endpoint serving cached real cricket matches from SportScore."""

    permission_classes = [AllowAny]

    def get(self, request):
        date_param = request.query_params.get('date')
        if date_param is not None:
            try:
                date_param = parse_iso_date(date_param.strip())
            except ValueError as exc:
                raise ValidationError({'date': 'date must be in YYYY-MM-DD format.'}) from exc

        status_filter = request.query_params.get('status')
        if status_filter:
            status_filter = status_filter.strip().lower()
            valid_statuses = set(Match.Status.values)
            if status_filter not in valid_statuses:
                raise ValidationError(
                    {'status': f'Invalid status. Must be one of: {", ".join(sorted(valid_statuses))}.'}
                )
        else:
            status_filter = None

        try:
            payload = get_real_matches(date_str=date_param, status_filter=status_filter)
        except SportScoreServiceError as exc:
            return Response(
                {
                    'detail': str(exc),
                    'attribution': SPORTSCORE_ATTRIBUTION,
                },
                status=exc.status_code,
            )

        return Response(payload, status=status.HTTP_200_OK)


class RealMatchDetailView(APIView):
    """Public endpoint serving cached real cricket match details from SportScore."""

    permission_classes = [AllowAny]

    def get(self, request, slug):
        try:
            payload = get_real_match_detail(slug)
        except SportScoreServiceError as exc:
            return Response(
                {
                    'detail': str(exc),
                    'attribution': SPORTSCORE_ATTRIBUTION,
                },
                status=exc.status_code,
            )

        return Response(payload, status=status.HTTP_200_OK)
