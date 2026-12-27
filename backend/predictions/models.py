"""
Database models and scoring helpers for fan over predictions and match leaderboards.
"""

from django.conf import settings
from django.db import models

from matches.models import Innings, Match


BUCKET_ORDER = ('0-5', '6-10', '11+')


def get_bucket_for_runs(runs: int) -> str:
    """Map an actual over run total to its prediction bucket."""
    if runs <= 5:
        return '0-5'
    if runs <= 10:
        return '6-10'
    return '11+'


def calculate_prediction_points(predicted_bucket: str, actual_bucket: str) -> int:
    """Award 10 points for exact bucket, 3 for adjacent bucket, 0 otherwise."""
    pred_idx = BUCKET_ORDER.index(predicted_bucket)
    actual_idx = BUCKET_ORDER.index(actual_bucket)
    distance = abs(pred_idx - actual_idx)
    if distance == 0:
        return 10
    if distance == 1:
        return 3
    return 0


class Prediction(models.Model):
    """One fan's run-bucket prediction for a specific match innings and over."""

    class Bucket(models.TextChoices):
        ZERO_TO_FIVE = '0-5', '0-5'
        SIX_TO_TEN = '6-10', '6-10'
        ELEVEN_PLUS = '11+', '11+'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='predictions',
    )
    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name='predictions',
    )
    innings = models.ForeignKey(
        Innings,
        on_delete=models.CASCADE,
        related_name='predictions',
    )
    over_number = models.PositiveIntegerField()
    predicted_bucket = models.CharField(
        max_length=10,
        choices=Bucket.choices,
    )
    is_locked = models.BooleanField(default=False)
    is_scored = models.BooleanField(default=False)
    actual_runs = models.PositiveIntegerField(null=True, blank=True)
    actual_bucket = models.CharField(
        max_length=10,
        choices=Bucket.choices,
        null=True,
        blank=True,
    )
    points_awarded = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    scored_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-created_at', 'id')
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'innings', 'over_number'],
                name='unique_prediction_per_fan_innings_over',
            ),
        ]

    def __str__(self):
        return (
            f'User {self.user_id} | Match {self.match_id} '
            f'Inn {self.innings_id} Over {self.over_number}: {self.predicted_bucket}'
        )


class LeaderboardEntry(models.Model):
    """Per-match aggregated leaderboard score for a fan."""

    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name='leaderboard_entries',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='leaderboard_entries',
    )
    total_points = models.PositiveIntegerField(default=0)
    scored_predictions = models.PositiveIntegerField(default=0)
    exact_hits = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('-total_points', '-exact_hits', 'user_id')
        constraints = [
            models.UniqueConstraint(
                fields=['match', 'user'],
                name='unique_leaderboard_entry_per_match_user',
            ),
        ]

    def __str__(self):
        return f'Match {self.match_id} | User {self.user_id}: {self.total_points} pts'
