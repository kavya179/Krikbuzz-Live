"""
Asynchronous AI ball-by-ball commentary generation grounded strictly in delivery data.
"""

from concurrent.futures import ThreadPoolExecutor, wait
import json
import logging
import threading

from django.conf import settings
from django.db import connections

from ai_services.client import (
    GeminiSafetyBlockedError,
    GeminiServiceError,
    call_gemini_json,
)
from matches.realtime import broadcast_ball_commentary_event

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix='ai-commentary')
_pending_lock = threading.Lock()
_pending_futures = set()


def _build_commentary_prompt(context_data: dict) -> str:
    return (
        'You are a factual cricket match commentator.\n'
        'Write ONE short, crisp commentary line (maximum 25 words) for the latest delivery.\n'
        'STRICT RULES:\n'
        '- Use ONLY the facts in the JSON below (runs, extras, extra_type, is_wicket, wicket_details, innings, and scoreboard).\n'
        '- NEVER invent player names, shot types, bowling speeds, fielding positions, or statistics not in the JSON.\n'
        '- Respond strictly as JSON: {"commentary": "..."}\n\n'
        f'Delivery & Scoreboard JSON:\n{json.dumps(context_data)}'
    )


def build_commentary_context(delivery, match, innings, scoreboard: dict) -> dict:
    """Build a minimal, strictly factual context dict for ball commentary."""
    return {
        'match': {
            'team_a': match.team_a,
            'team_b': match.team_b,
            'venue': match.venue,
            'status': match.status,
        },
        'innings': {
            'innings_number': innings.innings_number,
            'batting_team': innings.batting_team,
            'bowling_team': innings.bowling_team,
        },
        'delivery': {
            'over_number': delivery.over_number,
            'ball_number': delivery.ball_number,
            'batsman': delivery.batsman or None,
            'bowler': delivery.bowler or None,
            'runs': delivery.runs,
            'extras': delivery.extras,
            'extra_type': delivery.extra_type,
            'is_wicket': delivery.is_wicket,
            'wicket_details': delivery.wicket_details,
        },
        'scoreboard': {
            'total_runs': scoreboard['total_runs'],
            'wickets': scoreboard['wickets'],
            'overs': scoreboard['overs'],
            'run_rate': scoreboard['run_rate'],
        },
    }


def generate_ball_commentary(context_data: dict, timeout: float = 8.0) -> str:
    """Call Gemini synchronously to produce one short grounded commentary line."""
    data = call_gemini_json(
        _build_commentary_prompt(context_data),
        temperature=0.2,
        timeout=timeout,
    )
    commentary = str(data.get('commentary') or '').strip()
    if not commentary:
        raise GeminiServiceError('Gemini returned empty commentary.')
    return ' '.join(commentary.splitlines())[:280]


def _generate_and_persist_commentary(delivery_id: int, context_data: dict) -> None:
    from matches.models import BallDelivery

    try:
        commentary_line = generate_ball_commentary(context_data)
        updated = BallDelivery.objects.filter(pk=delivery_id, commentary='').update(
            commentary=commentary_line,
            commentary_status=BallDelivery.CommentaryStatus.READY,
        )
        if updated:
            row = (
                BallDelivery.objects.filter(pk=delivery_id)
                .values('match_id', 'match_sequence')
                .first()
            )
            if row:
                broadcast_ball_commentary_event(
                    row['match_id'],
                    {
                        'type': 'commentary',
                        'delivery_id': delivery_id,
                        'match_sequence': row['match_sequence'],
                        'commentary': commentary_line,
                        'commentary_status': BallDelivery.CommentaryStatus.READY,
                    },
                )
    except (GeminiServiceError, GeminiSafetyBlockedError) as exc:
        logger.debug('Skipped AI commentary for delivery %s: %s', delivery_id, exc)
        BallDelivery.objects.filter(pk=delivery_id, commentary='').update(
            commentary_status=BallDelivery.CommentaryStatus.FAILED,
        )
        row = (
            BallDelivery.objects.filter(pk=delivery_id)
            .values('match_id', 'match_sequence')
            .first()
        )
        if row:
            broadcast_ball_commentary_event(
                row['match_id'],
                {
                    'type': 'commentary',
                    'delivery_id': delivery_id,
                    'match_sequence': row['match_sequence'],
                    'commentary': '',
                    'commentary_status': BallDelivery.CommentaryStatus.FAILED,
                },
            )
    except Exception:
        logger.exception('Unexpected error generating AI commentary for delivery %s', delivery_id)
        BallDelivery.objects.filter(pk=delivery_id, commentary='').update(
            commentary_status=BallDelivery.CommentaryStatus.FAILED,
        )
    finally:
        connections.close_all()


def schedule_ball_commentary(delivery_id: int, context_data: dict) -> None:
    """
    Dispatch AI commentary generation in a background worker so live WebSockets are never blocked.
    """
    if not (getattr(settings, 'GEMINI_API_KEY', '') or '').strip():
        return

    future = _executor.submit(_generate_and_persist_commentary, delivery_id, context_data)
    with _pending_lock:
        _pending_futures.add(future)

    def _cleanup(done_future):
        with _pending_lock:
            _pending_futures.discard(done_future)

    future.add_done_callback(_cleanup)


def wait_for_commentary_tasks(timeout: float = 5.0) -> None:
    """Wait for any in-flight background commentary tasks (used by tests)."""
    with _pending_lock:
        snapshot = list(_pending_futures)
    if snapshot:
        wait(snapshot, timeout=timeout)
