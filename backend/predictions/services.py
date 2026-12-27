"""
Domain services for locking over predictions, computing actual over runs, and updating leaderboards.
"""

from django.db.models import F, Sum
from django.utils import timezone

from matches.models import BallDelivery
from predictions.models import (
    LeaderboardEntry,
    Prediction,
    calculate_prediction_points,
    get_bucket_for_runs,
)


def is_over_started(innings, over_number: int) -> bool:
    """Return True once any delivery of `over_number` has been bowled or passed."""
    if innings.legal_balls > over_number * 6:
        return True
    return innings.deliveries.filter(over_number=over_number).exists()


def get_next_predictable_over(innings) -> int:
    """Return the next over number in `innings` that has not started yet."""
    candidate = innings.legal_balls // 6
    if is_over_started(innings, candidate):
        return candidate + 1
    return candidate


def process_delivery_predictions(innings, delivery) -> None:
    """
    Lock predictions when an over starts and score completed overs inside the caller's transaction.
    """
    over_number = delivery.over_number

    # Lock any open predictions as soon as the first delivery of that over is recorded.
    Prediction.objects.filter(
        innings=innings,
        over_number=over_number,
        is_locked=False,
    ).update(is_locked=True)

    if not delivery.is_legal_delivery:
        return

    legal_in_over = (
        innings.deliveries.filter(over_number=over_number)
        .exclude(extra_type__in=BallDelivery.ILLEGAL_EXTRA_TYPES)
        .count()
    )
    if legal_in_over < 6:
        return

    pending_predictions = list(
        Prediction.objects.select_for_update()
        .filter(
            innings=innings,
            over_number=over_number,
            is_scored=False,
        )
        .select_related('user')
    )
    if not pending_predictions:
        return

    totals = innings.deliveries.filter(over_number=over_number).aggregate(
        bat_runs=Sum('runs'),
        extra_runs=Sum('extras'),
    )
    actual_runs = (totals['bat_runs'] or 0) + (totals['extra_runs'] or 0)
    actual_bucket = get_bucket_for_runs(actual_runs)
    scored_at = timezone.now()

    for prediction in pending_predictions:
        points = calculate_prediction_points(prediction.predicted_bucket, actual_bucket)
        prediction.is_locked = True
        prediction.is_scored = True
        prediction.actual_runs = actual_runs
        prediction.actual_bucket = actual_bucket
        prediction.points_awarded = points
        prediction.scored_at = scored_at
        prediction.save(
            update_fields=[
                'is_locked',
                'is_scored',
                'actual_runs',
                'actual_bucket',
                'points_awarded',
                'scored_at',
            ]
        )

        entry, created = LeaderboardEntry.objects.get_or_create(
            match=innings.match,
            user=prediction.user,
            defaults={
                'total_points': points,
                'scored_predictions': 1,
                'exact_hits': 1 if points == 10 else 0,
            },
        )
        if not created:
            LeaderboardEntry.objects.filter(pk=entry.pk).update(
                total_points=F('total_points') + points,
                scored_predictions=F('scored_predictions') + 1,
                exact_hits=F('exact_hits') + (1 if points == 10 else 0),
                updated_at=scored_at,
            )
