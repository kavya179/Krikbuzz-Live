"""
Django admin registration for Prediction and LeaderboardEntry.
"""

from django.contrib import admin

from predictions.models import LeaderboardEntry, Prediction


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
