"""
Ask the Match AI question answering grounded strictly in stored PostgreSQL match data.
"""

import json

from ai_services.client import (
    GeminiSafetyBlockedError,
    GeminiServiceError,
    call_gemini_json,
)
from matches.models import BallDelivery
from matches.realtime import build_scoreboard_payload

MAX_CONTEXT_DELIVERIES = 200
UNAVAILABLE_ANSWER = (
    'That information is unavailable in the stored match data.'
)


class AskMatchServiceUnavailableError(Exception):
    """Raised when Gemini cannot answer due to configuration, network, or output errors."""


def build_match_context(match) -> dict:
    """Assemble strictly stored Match, Innings, Scoreboard, and BallDelivery records."""
    innings_list = list(match.innings.order_by('innings_number', 'id'))
    deliveries = list(
        BallDelivery.objects.select_related('innings')
        .filter(match=match)
        .order_by('match_sequence', 'id')[:MAX_CONTEXT_DELIVERIES]
    )

    current_scoreboard = None
    if match.current_innings_id is not None:
        current_inn = next(
            (inn for inn in innings_list if inn.id == match.current_innings_id),
            None,
        )
        if current_inn is not None:
            current_scoreboard = build_scoreboard_payload(match, current_inn)

    return {
        'match': {
            'id': match.id,
            'team_a': match.team_a,
            'team_b': match.team_b,
            'status': match.status,
            'venue': match.venue,
            'start_time': match.start_time.isoformat(),
        },
        'current_scoreboard': current_scoreboard,
        'innings': [
            {
                'innings_number': inn.innings_number,
                'batting_team': inn.batting_team,
                'bowling_team': inn.bowling_team,
                'total_runs': inn.total_runs,
                'wickets': inn.wickets,
                'legal_balls': inn.legal_balls,
                'overs': inn.overs,
                'run_rate': inn.run_rate,
            }
            for inn in innings_list
        ],
        'deliveries': [
            {
                'seq': d.match_sequence,
                'innings_number': d.innings.innings_number,
                'sequence_number': d.sequence_number,
                'over_number': d.over_number,
                'ball_number': d.ball_number,
                'runs': d.runs,
                'extras': d.extras,
                'extra_type': d.extra_type,
                'is_legal_delivery': d.is_legal_delivery,
                'is_wicket': d.is_wicket,
                'wicket_details': d.wicket_details,
                'commentary': d.commentary,
            }
            for d in deliveries
        ],
    }


def _build_ask_prompt(context_data: dict, question: str) -> str:
    return (
        'You are a factual cricket match Q&A assistant.\n'
        'Answer the user question using ONLY the stored match JSON below.\n'
        'STRICT RULES:\n'
        '- NEVER guess, extrapolate, or invent players, statistics, umpires, weather, or events not explicitly present in the JSON.\n'
        f'- If the answer cannot be found in the JSON, reply clearly that the information is unavailable (for example: "{UNAVAILABLE_ANSWER}").\n'
        '- Respond strictly as JSON: {"answer": "..."}\n\n'
        f'Stored Match JSON:\n{json.dumps(context_data)}\n\n'
        f'Question: {json.dumps(question)}'
    )


def answer_match_question(match, question: str, timeout: float = 8.0) -> str:
    """
    Answer a fan's question about `match` using stored match data and Gemini.

    Raises:
        AskMatchServiceUnavailableError: if Gemini fails or returns invalid output.
    """
    context_data = build_match_context(match)
    prompt = _build_ask_prompt(context_data, question)

    try:
        data = call_gemini_json(prompt, temperature=0.0, timeout=timeout)
    except (GeminiServiceError, GeminiSafetyBlockedError) as exc:
        raise AskMatchServiceUnavailableError(
            'AI match assistant is temporarily unavailable.'
        ) from exc

    answer = str(data.get('answer') or '').strip()
    if not answer:
        raise AskMatchServiceUnavailableError(
            'AI match assistant returned an empty answer.'
        )

    return answer
