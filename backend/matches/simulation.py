"""
Deterministic/realistic match simulation engine reusing existing innings and ball creation logic.
"""

import random
import time

from django.db import transaction

from matches.models import BallDelivery, Innings, Match, compute_innings_result
from matches.realtime import (
    broadcast_match_status_event,
    build_match_status_event_payload,
)
from matches.serializers import (
    BallDeliveryCreateSerializer,
    InningsCreateSerializer,
    InningsSerializer,
)

# Weighted cricket delivery outcomes: (weight, payload_factory)
OUTCOME_TABLE = (
    (30, lambda rng: {'runs': 0, 'extra_type': BallDelivery.ExtraType.NONE}),
    (32, lambda rng: {'runs': 1, 'extra_type': BallDelivery.ExtraType.NONE}),
    (10, lambda rng: {'runs': 2, 'extra_type': BallDelivery.ExtraType.NONE}),
    (2, lambda rng: {'runs': 3, 'extra_type': BallDelivery.ExtraType.NONE}),
    (11, lambda rng: {'runs': 4, 'extra_type': BallDelivery.ExtraType.NONE}),
    (5, lambda rng: {'runs': 6, 'extra_type': BallDelivery.ExtraType.NONE}),
    (4, lambda rng: {'runs': 0, 'extra_type': BallDelivery.ExtraType.WIDE, 'extras': 1}),
    (
        2,
        lambda rng: {
            'runs': rng.choice((0, 1, 4)),
            'extra_type': BallDelivery.ExtraType.NO_BALL,
            'extras': 1,
        },
    ),
    (
        4,
        lambda rng: {
            'runs': 0,
            'extra_type': BallDelivery.ExtraType.NONE,
            'is_wicket': True,
            'wicket_details': {'kind': rng.choice(('bowled', 'caught', 'lbw', 'stumped'))},
        },
    ),
)

_OUTCOME_WEIGHTS = [weight for weight, _ in OUTCOME_TABLE]
_OUTCOME_FACTORIES = [factory for _, factory in OUTCOME_TABLE]


class SimulationConflictError(Exception):
    """Raised when a match is already simulating or already completed."""


def _generate_delivery_payload(rng: random.Random) -> dict:
    factory = rng.choices(_OUTCOME_FACTORIES, weights=_OUTCOME_WEIGHTS, k=1)[0]
    return factory(rng)


def _acquire_simulation_lock(match_id: int) -> Match:
    with transaction.atomic():
        locked_match = Match.objects.select_for_update().get(pk=match_id)
        if locked_match.is_simulating:
            raise SimulationConflictError('A simulation is already running for this match.')
        if locked_match.status == Match.Status.COMPLETED:
            raise SimulationConflictError('Match is already completed.')
        locked_match.is_simulating = True
        locked_match.save(update_fields=['is_simulating', 'updated_at'])
        return locked_match


def _ensure_innings(match: Match, innings_number: int, batting_team: str, bowling_team: str) -> Innings:
    existing = Innings.objects.filter(match=match, innings_number=innings_number).first()
    if existing is not None:
        if match.current_innings_id != existing.id:
            match.current_innings = existing
            match.save(update_fields=['current_innings', 'updated_at'])
        return existing

    serializer = InningsCreateSerializer(
        data={
            'innings_number': innings_number,
            'batting_team': batting_team,
            'bowling_team': bowling_team,
        },
        context={'match': match},
    )
    serializer.is_valid(raise_exception=True)
    return serializer.save()


def _simulate_innings(
    match: Match,
    innings: Innings,
    max_legal_balls: int,
    rng: random.Random,
    *,
    target_runs: int | None = None,
    delay_seconds: float = 0.0,
) -> int:
    deliveries_count = 0
    innings.refresh_from_db()

    while innings.legal_balls < max_legal_balls and innings.wickets < 10:
        if target_runs is not None and innings.total_runs >= target_runs:
            break

        payload = _generate_delivery_payload(rng)
        payload['innings_id'] = innings.id

        serializer = BallDeliveryCreateSerializer(
            data=payload,
            context={'match': match},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        deliveries_count += 1
        innings.refresh_from_db()

        if delay_seconds > 0:
            time.sleep(delay_seconds)

    return deliveries_count


def _build_match_result(innings1: Innings, innings2: Innings) -> str:
    return compute_innings_result(innings1, innings2)


def simulate_match(
    match_id: int,
    *,
    overs_per_innings: int = 2,
    seed: int | None = None,
    delay_seconds: float = 0.0,
) -> dict:
    """
    Simulate an entire match (or remaining innings) atomically ball-by-ball.

    Reuses `InningsCreateSerializer` and `BallDeliveryCreateSerializer` so sequence numbers,
    scoreboard snapshots, over predictions/leaderboards, WebSocket broadcasts, and optional
    AI commentary all execute identically to manual admin scoring.
    """
    match = _acquire_simulation_lock(match_id)
    rng = random.Random(seed)
    max_legal_balls = overs_per_innings * 6
    total_deliveries = 0

    try:
        innings1 = _ensure_innings(match, 1, match.team_a, match.team_b)
        match.refresh_from_db()

        # Simulate innings 1 if innings 2 has not started yet
        if not Innings.objects.filter(match=match, innings_number=2).exists():
            total_deliveries += _simulate_innings(
                match,
                innings1,
                max_legal_balls,
                rng,
                delay_seconds=delay_seconds,
            )
            innings1.refresh_from_db()

        innings2 = _ensure_innings(
            match,
            2,
            innings1.bowling_team,
            innings1.batting_team,
        )
        match.refresh_from_db()

        target_runs = innings1.total_runs + 1
        total_deliveries += _simulate_innings(
            match,
            innings2,
            max_legal_balls,
            rng,
            target_runs=target_runs,
            delay_seconds=delay_seconds,
        )

        innings1.refresh_from_db()
        innings2.refresh_from_db()
        result_text = _build_match_result(innings1, innings2)

        with transaction.atomic():
            locked_match = Match.objects.select_for_update().get(pk=match.id)
            already_completed = locked_match.status == Match.Status.COMPLETED
            locked_match.status = Match.Status.COMPLETED
            locked_match.current_innings = innings2
            locked_match.save(update_fields=['status', 'current_innings', 'updated_at'])

            if not already_completed:
                status_payload = build_match_status_event_payload(
                    locked_match,
                    innings2,
                    result=result_text,
                )
                transaction.on_commit(
                    lambda: broadcast_match_status_event(locked_match.id, status_payload)
                )

        return {
            'match_id': match.id,
            'status': Match.Status.COMPLETED,
            'overs_per_innings': overs_per_innings,
            'deliveries_simulated': total_deliveries,
            'result': result_text,
            'innings': InningsSerializer([innings1, innings2], many=True).data,
        }
    finally:
        Match.objects.filter(pk=match_id).update(is_simulating=False)
