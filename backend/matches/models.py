"""
Database models for cricket matches, innings, and ball-by-ball deliveries.
"""

from django.core.exceptions import ValidationError
from django.db import models


def compute_innings_result(innings1, innings2) -> str:
    """Compute official match result text from two completed innings totals."""
    if innings2.total_runs > innings1.total_runs:
        wickets_remaining = max(0, 10 - innings2.wickets)
        return f'{innings2.batting_team} won by {wickets_remaining} wicket(s)'
    if innings1.total_runs > innings2.total_runs:
        margin = innings1.total_runs - innings2.total_runs
        return f'{innings1.batting_team} won by {margin} run(s)'
    return 'Match tied'


class Match(models.Model):
    """Represents a cricket fixture and its current live state."""

    class Status(models.TextChoices):
        UPCOMING = 'upcoming', 'Upcoming'
        LIVE = 'live', 'Live'
        COMPLETED = 'completed', 'Completed'

    team_a = models.CharField(max_length=100)
    team_b = models.CharField(max_length=100)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UPCOMING,
    )
    venue = models.CharField(max_length=200)
    start_time = models.DateTimeField()
    current_innings = models.ForeignKey(
        'Innings',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='active_for_matches',
    )
    lineups = models.JSONField(default=dict, blank=True)
    is_simulating = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('start_time', 'id')
        verbose_name_plural = 'matches'

    def clean(self):
        if self.team_a.strip().lower() == self.team_b.strip().lower():
            raise ValidationError('team_a and team_b must be different teams.')
        if self.current_innings and self.current_innings.match_id != self.id:
            raise ValidationError('current_innings must belong to this match.')

    @property
    def result(self) -> str | None:
        """Return computed match result summary for completed matches with two innings."""
        if self.status != self.Status.COMPLETED:
            return None
        innings_list = sorted(
            self.innings.all(),
            key=lambda inn: (inn.innings_number, inn.id),
        )
        if len(innings_list) < 2:
            return None
        return compute_innings_result(innings_list[0], innings_list[1])

    def __str__(self):
        return f'{self.team_a} vs {self.team_b} ({self.status})'


class Innings(models.Model):
    """Represents one innings within a match with live totals and legal ball count."""

    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name='innings',
    )
    batting_team = models.CharField(max_length=100)
    bowling_team = models.CharField(max_length=100)
    innings_number = models.PositiveSmallIntegerField()
    total_runs = models.PositiveIntegerField(default=0)
    wickets = models.PositiveSmallIntegerField(default=0)
    legal_balls = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ('innings_number', 'id')
        verbose_name_plural = 'innings'
        constraints = [
            models.UniqueConstraint(
                fields=['match', 'innings_number'],
                name='unique_innings_number_per_match',
            ),
        ]

    @property
    def overs(self) -> str:
        """Return cricket overs notation calculated from legal balls only."""
        return f'{self.legal_balls // 6}.{self.legal_balls % 6}'

    @property
    def run_rate(self) -> float:
        """Return current run rate (runs per 6 legal balls), rounded to 2 decimals."""
        if self.legal_balls == 0:
            return 0.0
        return round((self.total_runs * 6) / self.legal_balls, 2)

    def __str__(self):
        return f'{self.match_id} - Innings {self.innings_number}: {self.batting_team}'


class BallDelivery(models.Model):
    """Represents a single delivery in an innings, with per-innings and per-match sequences."""

    class ExtraType(models.TextChoices):
        NONE = 'none', 'None'
        WIDE = 'wide', 'Wide'
        NO_BALL = 'no_ball', 'No Ball'
        BYE = 'bye', 'Bye'
        LEG_BYE = 'leg_bye', 'Leg Bye'

    class CommentaryStatus(models.TextChoices):
        NONE = 'none', 'None'
        PENDING = 'pending', 'Pending'
        READY = 'ready', 'Ready'
        FAILED = 'failed', 'Failed'

    ILLEGAL_EXTRA_TYPES = (ExtraType.WIDE, ExtraType.NO_BALL)

    match = models.ForeignKey(
        Match,
        on_delete=models.CASCADE,
        related_name='deliveries',
    )
    innings = models.ForeignKey(
        Innings,
        on_delete=models.CASCADE,
        related_name='deliveries',
    )
    sequence_number = models.PositiveIntegerField()
    match_sequence = models.PositiveIntegerField()
    over_number = models.PositiveIntegerField()
    ball_number = models.PositiveSmallIntegerField()
    runs = models.PositiveSmallIntegerField(default=0)
    extras = models.PositiveSmallIntegerField(default=0)
    extra_type = models.CharField(
        max_length=20,
        choices=ExtraType.choices,
        default=ExtraType.NONE,
    )
    is_wicket = models.BooleanField(default=False)
    wicket_details = models.JSONField(null=True, blank=True)
    batsman = models.CharField(max_length=120, blank=True, default='')
    bowler = models.CharField(max_length=120, blank=True, default='')
    commentary = models.TextField(blank=True, default='')
    commentary_status = models.CharField(
        max_length=16,
        choices=CommentaryStatus.choices,
        default=CommentaryStatus.NONE,
    )
    scoreboard_snapshot = models.JSONField(null=True, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ('sequence_number', 'id')
        verbose_name_plural = 'ball deliveries'
        constraints = [
            models.UniqueConstraint(
                fields=['innings', 'sequence_number'],
                name='unique_sequence_number_per_innings',
            ),
            models.UniqueConstraint(
                fields=['match', 'match_sequence'],
                name='unique_match_sequence_per_match',
            ),
        ]

    @property
    def is_legal_delivery(self) -> bool:
        """No-balls and wides do not count as legal deliveries."""
        return self.extra_type not in self.ILLEGAL_EXTRA_TYPES

    @property
    def total_delivery_runs(self) -> int:
        return self.runs + self.extras

    def save(self, *args, **kwargs):
        if self.match_id is None and self.innings_id is not None:
            self.match_id = self.innings.match_id
        if self.match_sequence is None and self.match_id is not None:
            last = (
                BallDelivery.objects.filter(match_id=self.match_id)
                .order_by('-match_sequence')
                .values_list('match_sequence', flat=True)
                .first()
            )
            self.match_sequence = (last + 1) if last else 1
        super().save(*args, **kwargs)

    def __str__(self):
        return (
            f'Match {self.match_id} | Seq {self.match_sequence} '
            f'(Innings {self.innings_id} #{self.sequence_number}, {self.over_number}.{self.ball_number})'
        )
