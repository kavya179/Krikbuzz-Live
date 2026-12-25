"""
Django admin registration for Match, Innings, and BallDelivery.
"""

from django.contrib import admin

from matches.models import BallDelivery, Innings, Match


@admin.register(Match)
class MatchAdmin(admin.ModelAdmin):
    list_display = ('id', 'team_a', 'team_b', 'status', 'venue', 'start_time', 'current_innings')
    list_filter = ('status',)
    search_fields = ('team_a', 'team_b', 'venue')


@admin.register(Innings)
class InningsAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'match',
        'innings_number',
        'batting_team',
        'bowling_team',
        'total_runs',
        'wickets',
        'legal_balls',
    )
    list_filter = ('innings_number',)


@admin.register(BallDelivery)
class BallDeliveryAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'innings',
        'sequence_number',
        'over_number',
        'ball_number',
        'runs',
        'extras',
        'extra_type',
        'is_wicket',
        'timestamp',
    )
    list_filter = ('extra_type', 'is_wicket')
