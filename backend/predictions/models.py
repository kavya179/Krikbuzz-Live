"""
Database models and scoring helpers for fan over predictions, next-delivery predictions,
and match leaderboards.
"""

from django.conf import settings
from django.db import models

from matches.models import BallDelivery, Innings, Match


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


def classify_delivery_outcome(delivery: BallDelivery) -> str:
    """
    Deterministically map a committed `BallDelivery` record to a next-delivery outcome key.
    """
    if delivery.is_wicket:
        return DeliveryPrediction.Outcome.WICKET
    if delivery.extra_type == BallDelivery.ExtraType.WIDE:
        return DeliveryPrediction.Outcome.WIDE
    if delivery.extra_type == BallDelivery.ExtraType.NO_BALL:
        return DeliveryPrediction.Outcome.NO_BALL

    effective_runs = (
        delivery.runs
        if delivery.extra_type == BallDelivery.ExtraType.NONE
        else delivery.runs + delivery.extras
    )
    if effective_runs == 1:
        return DeliveryPrediction.Outcome.ONE
    if effective_runs == 2:
        return DeliveryPrediction.Outcome.TWO
    if effective_runs == 3:
        return DeliveryPrediction.Outcome.THREE
    if effective_runs == 4:
        return DeliveryPrediction.Outcome.FOUR
    if effective_runs == 6:
        return DeliveryPrediction.Outcome.SIX
    return DeliveryPrediction.Outcome.DOT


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


class DeliveryPrediction(models.Model):
    """One fan's next-ball outcome prediction for a specific upcoming delivery in an innings."""

    class Outcome(models.TextChoices):
        DOT = 'dot', 'Dot ball'
        ONE = '1', '1 run'
        TWO = '2', '2 runs'
        THREE = '3', '3 runs'
        FOUR = '4', 'Four'
        SIX = '6', 'Six'
        WICKET = 'wicket', 'Wicket'
        WIDE = 'wide', 'Wide'
        NO_BALL = 'no_ball', 'No-ball'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='delivery_predictions',
    )
    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name='delivery_predictions',
    )
    innings = models.ForeignKey(
        Innings,
        on_delete=models.CASCADE,
        related_name='delivery_predictions',
    )
    target_sequence_number = models.PositiveIntegerField()
    predicted_outcome = models.CharField(
        max_length=16,
        choices=Outcome.choices,
    )
    is_locked = models.BooleanField(default=False)
    is_scored = models.BooleanField(default=False)
    actual_delivery = models.ForeignKey(
        BallDelivery,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='evaluated_predictions',
    )
    actual_outcome = models.CharField(
        max_length=16,
        choices=Outcome.choices,
        null=True,
        blank=True,
    )
    is_correct = models.BooleanField(null=True, blank=True)
    points_awarded = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    scored_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ('-created_at', '-id')
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'innings', 'target_sequence_number'],
                name='unique_delivery_prediction_per_fan_innings_seq',
            ),
        ]

    def __str__(self):
        return (
            f'User {self.user_id} | Match {self.match_id} '
            f'Inn {self.innings_id} Ball #{self.target_sequence_number}: {self.predicted_outcome}'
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
