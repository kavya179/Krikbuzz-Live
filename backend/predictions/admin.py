"""
Django admin registration for Prediction and LeaderboardEntry.
"""

from django.contrib import admin

from predictions.models import DeliveryPrediction, LeaderboardEntry, Prediction


@admin.register(Prediction)
class PredictionAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'user',
        'match',
        'innings',
        'over_number',
        'predicted_bucket',
        'is_locked',
        'is_scored',
        'actual_runs',
        'points_awarded',
    )
    list_filter = ('predicted_bucket', 'is_locked', 'is_scored')


@admin.register(LeaderboardEntry)
class LeaderboardEntryAdmin(admin.ModelAdmin):
    list_display = ('id', 'match', 'user', 'total_points', 'scored_predictions', 'exact_hits')


@admin.register(DeliveryPrediction)
class DeliveryPredictionAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'user',
        'match',
        'innings',
        'target_sequence_number',
        'predicted_outcome',
        'is_locked',
        'is_scored',
        'actual_outcome',
        'is_correct',
        'points_awarded',
    )
    list_filter = ('predicted_outcome', 'is_locked', 'is_scored', 'is_correct')
