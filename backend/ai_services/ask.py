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

MAX_CONTEXT_DELIVERIES = 300
UNAVAILABLE_ANSWER = (
    'That information is unavailable in the stored match data.'
)


class AskMatchServiceUnavailableError(Exception):
    """Raised when Gemini cannot answer due to configuration, quota, network, or output errors."""

    def __init__(
        self,
        message: str = 'AI match assistant is temporarily unavailable.',
        *,
        code: str = 'service_unavailable',
        http_status: int = 503,
    ):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def _build_overs_and_wickets(deliveries: list[BallDelivery]) -> tuple[list[dict], list[dict]]:
    overs_map: dict[tuple[int, int], dict] = {}
    wickets: list[dict] = []

    for d in deliveries:
        inn_num = d.innings.innings_number
        key = (inn_num, d.over_number)
        bucket = overs_map.get(key)
        if bucket is None:
            bucket = {
                'innings_number': inn_num,
                'over_number': d.over_number,
                'over_display': d.over_number + 1,
                'runs': 0,
                'extras': 0,
                'wickets': 0,
                'legal_balls': 0,
                'wicket_events': [],
            }
            overs_map[key] = bucket

        bucket['runs'] += d.runs + d.extras
        bucket['extras'] += d.extras
        if d.is_legal_delivery:
            bucket['legal_balls'] += 1
        if d.is_wicket:
            bucket['wickets'] += 1
            wicket_info = {
                'innings_number': inn_num,
                'over_number': d.over_number,
                'ball_number': d.ball_number,
                'wicket_details': d.wicket_details,
                'commentary': d.commentary,
            }
            bucket['wicket_events'].append(wicket_info)
            wickets.append(wicket_info)

    return list(overs_map.values()), wickets


def build_match_context(match) -> dict:
    """Assemble strictly stored Match, Innings, Scoreboard, Over Summaries, and BallDelivery records."""
    innings_list = list(match.innings.order_by('innings_number', 'id'))
    all_deliveries = list(
        BallDelivery.objects.select_related('innings')
        .filter(match=match)
        .order_by('match_sequence', 'id')
    )
    overs_summary, wickets = _build_overs_and_wickets(all_deliveries)
    recent_deliveries = all_deliveries[-MAX_CONTEXT_DELIVERIES:]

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
            'result': match.result,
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
        'overs_summary': overs_summary,
        'wickets': wickets,
        'deliveries': [
            {
                'seq': d.match_sequence,
                'innings_number': d.innings.innings_number,
                'sequence_number': d.sequence_number,
                'over_number': d.over_number,
                'ball_number': d.ball_number,
                'batsman': d.batsman or None,
                'bowler': d.bowler or None,
                'runs': d.runs,
                'extras': d.extras,
                'extra_type': d.extra_type,
                'is_legal_delivery': d.is_legal_delivery,
                'is_wicket': d.is_wicket,
                'wicket_details': d.wicket_details,
                'commentary': d.commentary,
            }
            for d in recent_deliveries
        ],
        'data_note': (
            'Note: Innings store team-level totals and deliveries store ball-by-ball runs, extras, '
            'wickets, and commentary. Individual batter or bowler names/scores are only available '
            'if explicitly recorded in wicket_details or commentary; never invent missing player statistics.'
        ),
    }


def _build_ask_prompt(context_data: dict, question: str) -> str:
    return (
        'You are a factual cricket match Q&A assistant.\n'
        'Answer the user question using ONLY the stored match JSON below.\n'
        'STRICT RULES:\n'
        '- NEVER guess, extrapolate, or invent player names, batter runs, bowler figures, umpires, weather, or events not explicitly present in the JSON.\n'
        '- Use current_scoreboard, innings, overs_summary, wickets, and deliveries to answer questions about scores, batting/bowling teams, overs, run rate, wickets, and over recaps.\n'
        f'- If the requested fact (for example, an unrecorded player name or individual batsman runs) is not in the JSON, reply clearly that the information is unavailable (for example: "{UNAVAILABLE_ANSWER}").\n'
        '- Respond strictly as JSON: {"answer": "..."}\n\n'
        f'Stored Match JSON:\n{json.dumps(context_data)}\n\n'
        f'Question: {json.dumps(question)}'
    )


def answer_match_question(match, question: str, timeout: float = 10.0) -> str:
    """
    Answer a fan's question about `match` using stored match data and Gemini.

    Raises:
        AskMatchServiceUnavailableError: if Gemini fails or returns invalid output.
    """
    context_data = build_match_context(match)
    prompt = _build_ask_prompt(context_data, question)

    try:
        data = call_gemini_json(prompt, temperature=0.0, timeout=timeout)
    except GeminiSafetyBlockedError as exc:
        raise AskMatchServiceUnavailableError(
            'AI match assistant could not respond safely to this prompt.',
            code='safety_blocked',
            http_status=503,
        ) from exc
    except GeminiServiceError as exc:
        raise AskMatchServiceUnavailableError(
            str(exc) or 'AI match assistant is temporarily unavailable.',
            code=exc.code,
            http_status=exc.http_status,
        ) from exc

    answer = str(data.get('answer') or '').strip()
    if not answer:
        raise AskMatchServiceUnavailableError(
            'AI match assistant returned an empty answer.',
            code='invalid_response',
            http_status=503,
        )

    return answer
