"""
Domain services for locking and scoring over predictions, next-delivery predictions,
and fan leaderboards.
"""

from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from matches.models import BallDelivery
from predictions.models import (
    DeliveryPrediction,
    LeaderboardEntry,
    Prediction,
    calculate_prediction_points,
    classify_delivery_outcome,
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


def get_next_delivery_sequence(innings) -> int:
    """Return the next upcoming per-innings delivery `sequence_number`."""
    last_seq = (
        innings.deliveries.order_by('-sequence_number')
        .values_list('sequence_number', flat=True)
        .first()
    )
    return (last_seq + 1) if last_seq else 1


def _award_leaderboard_points(match, user, points: int, *, is_exact: bool, scored_at) -> None:
    entry, created = LeaderboardEntry.objects.get_or_create(
        match=match,
        user=user,
        defaults={
            'total_points': points,
            'scored_predictions': 1,
            'exact_hits': 1 if is_exact else 0,
        },
    )
    if not created:
        LeaderboardEntry.objects.filter(pk=entry.pk).update(
            total_points=F('total_points') + points,
            scored_predictions=F('scored_predictions') + 1,
            exact_hits=F('exact_hits') + (1 if is_exact else 0),
            updated_at=scored_at,
        )


def evaluate_delivery_predictions(innings, delivery) -> int:
    """
    Idempotently lock and score all pending next-delivery predictions matching `delivery`.

    Correct prediction = +10 points; incorrect = 0 points.
    Guards against duplicate scoring with `select_for_update()` and `is_scored=False`.
    """
    with transaction.atomic():
        pending = list(
            DeliveryPrediction.objects.select_for_update()
            .filter(
                innings=innings,
                target_sequence_number=delivery.sequence_number,
                is_scored=False,
            )
            .select_related('user')
        )
        if not pending:
            return 0

        actual_outcome = classify_delivery_outcome(delivery)
        scored_at = timezone.now()

        for prediction in pending:
            is_correct = prediction.predicted_outcome == actual_outcome
            points = 10 if is_correct else 0
            prediction.is_locked = True
            prediction.is_scored = True
            prediction.actual_delivery = delivery
            prediction.actual_outcome = actual_outcome
            prediction.is_correct = is_correct
            prediction.points_awarded = points
            prediction.scored_at = scored_at
            prediction.save(
                update_fields=[
                    'is_locked',
                    'is_scored',
                    'actual_delivery',
                    'actual_outcome',
                    'is_correct',
                    'points_awarded',
                    'scored_at',
                ]
            )
            _award_leaderboard_points(
                innings.match,
                prediction.user,
                points,
                is_exact=is_correct,
                scored_at=scored_at,
            )

        return len(pending)


def process_delivery_predictions(innings, delivery) -> None:
    """
    Lock/score next-delivery predictions for `delivery` and over predictions inside caller transaction.
    """
    evaluate_delivery_predictions(innings, delivery)

    over_number = delivery.over_number

    # Lock any open over predictions as soon as the first delivery of that over is recorded.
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
        _award_leaderboard_points(
            innings.match,
            prediction.user,
            points,
            is_exact=(points == 10),
            scored_at=scored_at,
        )


def get_user_prediction_stats(user, *, match=None) -> dict:
    """Compute a fan's total points, scored count, exact hits, and accuracy percentage."""
    delivery_qs = DeliveryPrediction.objects.filter(user=user, is_scored=True)
    over_qs = Prediction.objects.filter(user=user, is_scored=True)
    if match is not None:
        delivery_qs = delivery_qs.filter(match=match)
        over_qs = over_qs.filter(match=match)

    delivery_agg = delivery_qs.aggregate(pts=Sum('points_awarded'))
    over_agg = over_qs.aggregate(pts=Sum('points_awarded'))

    total_points = (delivery_agg['pts'] or 0) + (over_agg['pts'] or 0)
    delivery_total = delivery_qs.count()
    over_total = over_qs.count()
    scored_predictions = delivery_total + over_total

    delivery_correct = delivery_qs.filter(is_correct=True).count()
    over_correct = over_qs.filter(points_awarded=10).count()
    correct_predictions = delivery_correct + over_correct

    accuracy = (
        round((correct_predictions / scored_predictions) * 100, 1)
        if scored_predictions > 0
        else 0.0
    )

    return {
        'total_points': total_points,
        'scored_predictions': scored_predictions,
        'correct_predictions': correct_predictions,
        'accuracy': accuracy,
    }


def get_global_leaderboard(limit: int = 50) -> list[dict]:
    """Return global fan rankings aggregated across all matches."""
    rows = (
        LeaderboardEntry.objects.select_related('user')
        .values('user_id', 'user__name')
        .annotate(
            total_points=Sum('total_points'),
            scored_predictions=Sum('scored_predictions'),
            exact_hits=Sum('exact_hits'),
        )
        .order_by('-total_points', '-exact_hits', 'user_id')[:limit]
    )

    leaderboard = []
    for index, row in enumerate(rows, start=1):
        scored = row['scored_predictions'] or 0
        exact = row['exact_hits'] or 0
        accuracy = round((exact / scored) * 100, 1) if scored > 0 else 0.0
        leaderboard.append({
            'rank': index,
            'user_id': row['user_id'],
            'name': row['user__name'],
            'total_points': row['total_points'] or 0,
            'scored_predictions': scored,
            'exact_hits': exact,
            'accuracy': accuracy,
        })
    return leaderboard
