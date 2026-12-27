"""
Serializers for fan over predictions and match leaderboard entries.
"""

from django.db import IntegrityError, transaction
from rest_framework import serializers

from matches.models import Innings, Match
from predictions.models import LeaderboardEntry, Prediction
from predictions.services import get_next_predictable_over, is_over_started


class PredictionSerializer(serializers.ModelSerializer):
    """Read serializer for a fan's over prediction."""

    innings_number = serializers.IntegerField(source='innings.innings_number', read_only=True)

    class Meta:
        model = Prediction
        fields = (
            'id',
            'match',
            'innings',
            'innings_number',
            'over_number',
            'predicted_bucket',
            'is_locked',
            'is_scored',
            'actual_runs',
            'actual_bucket',
            'points_awarded',
            'created_at',
            'scored_at',
        )
        read_only_fields = fields


class PredictionCreateSerializer(serializers.Serializer):
    """Serializer for submitting one prediction per fan per innings and over."""

    innings_id = serializers.IntegerField(required=False)
    over_number = serializers.IntegerField(min_value=0, required=False)
    predicted_bucket = serializers.ChoiceField(choices=Prediction.Bucket.choices)

    def to_internal_value(self, data):
        if isinstance(data, dict) and 'predicted_bucket' not in data and 'bucket' in data:
            data = {**data, 'predicted_bucket': data['bucket']}
        return super().to_internal_value(data)

    def create(self, validated_data):
        match = self.context['match']
        user = self.context['request'].user
        innings_id = validated_data.get('innings_id')
        over_number = validated_data.get('over_number')
        predicted_bucket = validated_data['predicted_bucket']

        with transaction.atomic():
            locked_match = Match.objects.select_for_update().get(pk=match.pk)
            if locked_match.status == Match.Status.COMPLETED:
                raise serializers.ValidationError(
                    'Cannot submit predictions for a completed match.'
                )

            if innings_id is not None:
                try:
                    innings = Innings.objects.select_for_update().get(
                        pk=innings_id,
                        match=locked_match,
                    )
                except Innings.DoesNotExist as exc:
                    raise serializers.ValidationError(
                        {'innings_id': 'Innings not found for this match.'}
                    ) from exc
            elif locked_match.current_innings_id is not None:
                innings = Innings.objects.select_for_update().get(
                    pk=locked_match.current_innings_id
                )
            else:
                raise serializers.ValidationError(
                    'Match has no active innings for predictions.'
                )

            if innings.wickets >= 10:
                raise serializers.ValidationError(
                    'Cannot submit predictions for a completed innings.'
                )

            if over_number is None:
                over_number = get_next_predictable_over(innings)

            if is_over_started(innings, over_number):
                raise serializers.ValidationError(
                    {
                        'over_number': (
                            'Predictions for this over are locked because the over has already started.'
                        )
                    }
                )

            if Prediction.objects.filter(
                user=user,
                innings=innings,
                over_number=over_number,
            ).exists():
                raise serializers.ValidationError(
                    'You have already submitted a prediction for this innings and over.'
                )

            try:
                prediction = Prediction.objects.create(
                    user=user,
                    match=locked_match,
                    innings=innings,
                    over_number=over_number,
                    predicted_bucket=predicted_bucket,
                )
            except IntegrityError as exc:
                raise serializers.ValidationError(
                    'You have already submitted a prediction for this innings and over.'
                ) from exc

        return prediction


class LeaderboardEntrySerializer(serializers.ModelSerializer):
    """Read serializer for public match leaderboard rows."""

    user_id = serializers.IntegerField(source='user.id', read_only=True)
    name = serializers.CharField(source='user.name', read_only=True)
    rank = serializers.IntegerField(read_only=True)

    class Meta:
        model = LeaderboardEntry
        fields = (
            'rank',
            'user_id',
            'name',
            'total_points',
            'scored_predictions',
            'exact_hits',
            'updated_at',
        )
        read_only_fields = fields
