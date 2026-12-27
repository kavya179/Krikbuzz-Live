"""
Ask the Match AI question answering grounded strictly in stored PostgreSQL or provider match data.
"""

import json

from ai_services.client import (
    GeminiSafetyBlockedError,
    GeminiServiceError,
    call_gemini_json,
)
from matches.models import BallDelivery
from matches.realtime import build_scoreboard_payload
from matches.sportscore import SportScoreServiceError, get_real_match_detail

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


def _normalize_player_entry(raw_player) -> dict | None:
    if isinstance(raw_player, str):
        name = raw_player.strip()
        return {'name': name} if name else None
    if not isinstance(raw_player, dict):
        return None
    name = str(raw_player.get('name') or raw_player.get('player') or '').strip()
    if not name:
        return None
    entry = {'name': name}
    role = str(raw_player.get('role') or raw_player.get('position') or '').strip()
    if role:
        entry['role'] = role
    if raw_player.get('is_captain') or raw_player.get('captain'):
        entry['is_captain'] = True
    if raw_player.get('is_wicketkeeper') or raw_player.get('wicketkeeper') or raw_player.get('is_wk'):
        entry['is_wicketkeeper'] = True
    return entry


def _extract_team_lineup_block(raw_lineups, team_key: str, team_name: str, side_key: str) -> dict:
    empty = {
        'lineup_status': 'unavailable',
        'playing_xi': [],
        'squad': [],
        'substitutes': [],
        'captain': None,
        'wicketkeeper': None,
    }
    if not isinstance(raw_lineups, dict):
        return empty

    team_block = (
        raw_lineups.get(team_key)
        or raw_lineups.get(team_name)
        or raw_lineups.get(side_key)
    )
    if not isinstance(team_block, dict):
        return empty

    raw_status = str(team_block.get('status') or '').strip().lower()
    raw_xi = (
        team_block.get('playing_xi')
        or team_block.get('xi')
        or team_block.get('starting')
        or team_block.get('players')
        or []
    )
    raw_squad = team_block.get('squad') or []
    raw_subs = (
        team_block.get('substitutes')
        or team_block.get('subs')
        or team_block.get('bench')
        or []
    )

    playing_xi = [p for p in (_normalize_player_entry(x) for x in raw_xi) if p]
    squad = [p for p in (_normalize_player_entry(x) for x in raw_squad) if p]
    substitutes = [p for p in (_normalize_player_entry(x) for x in raw_subs) if p]

    captain = team_block.get('captain') or next(
        (p['name'] for p in playing_xi + squad if p.get('is_captain')), None
    )
    wicketkeeper = team_block.get('wicketkeeper') or next(
        (p['name'] for p in playing_xi + squad if p.get('is_wicketkeeper')), None
    )

    if raw_status in ('confirmed', 'confirmed_playing_xi', 'official'):
        lineup_status = 'confirmed_playing_xi'
    elif raw_status in ('predicted', 'probable', 'expected'):
        lineup_status = 'predicted'
    elif raw_status in ('squad', 'announced_squad') or (squad and not playing_xi):
        lineup_status = 'squad'
    elif playing_xi:
        lineup_status = 'confirmed_playing_xi'
    else:
        lineup_status = 'unavailable'

    return {
        'lineup_status': lineup_status,
        'playing_xi': playing_xi,
        'squad': squad,
        'substitutes': substitutes,
        'captain': captain,
        'wicketkeeper': wicketkeeper,
    }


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
                'batsman': d.batsman or None,
                'bowler': d.bowler or None,
                'wicket_details': d.wicket_details,
                'commentary': d.commentary,
            }
            bucket['wicket_events'].append(wicket_info)
            wickets.append(wicket_info)

    return list(overs_map.values()), wickets


def _build_scorecards_from_deliveries(innings_list, all_deliveries: list[BallDelivery]) -> tuple[list[dict], dict[str, set[str]]]:
    scorecards = []
    observed_by_team: dict[str, set[str]] = {}

    for inn in innings_list:
        inn_deliveries = [d for d in all_deliveries if d.innings_id == inn.id]
        batters: dict[str, dict] = {}
        bowlers: dict[str, dict] = {}
        extras_total = 0
        fours_total = 0
        sixes_total = 0
        fall_of_wickets = []
        running_score = 0
        running_wickets = 0

        for d in inn_deliveries:
            is_wide = d.extra_type == BallDelivery.ExtraType.WIDE
            is_no_ball = d.extra_type == BallDelivery.ExtraType.NO_BALL
            running_score += d.runs + d.extras
            extras_total += d.extras
            legal_bat_runs = 0 if is_wide else d.runs
            if legal_bat_runs == 4:
                fours_total += 1
            if legal_bat_runs == 6:
                sixes_total += 1

            batter_name = (d.batsman or '').strip()
            if batter_name:
                observed_by_team.setdefault(inn.batting_team, set()).add(batter_name)
                b_stat = batters.setdefault(
                    batter_name,
                    {
                        'name': batter_name,
                        'runs': 0,
                        'balls': 0,
                        'fours': 0,
                        'sixes': 0,
                        'strike_rate': 0.0,
                        'out': False,
                        'dismissal': None,
                    },
                )
                b_stat['runs'] += legal_bat_runs
                if not is_wide:
                    b_stat['balls'] += 1
                if legal_bat_runs == 4:
                    b_stat['fours'] += 1
                if legal_bat_runs == 6:
                    b_stat['sixes'] += 1
                if b_stat['balls'] > 0:
                    b_stat['strike_rate'] = round((b_stat['runs'] / b_stat['balls']) * 100, 2)

            bowler_name = (d.bowler or '').strip()
            if bowler_name:
                observed_by_team.setdefault(inn.bowling_team, set()).add(bowler_name)
                bw_stat = bowlers.setdefault(
                    bowler_name,
                    {
                        'name': bowler_name,
                        'legal_balls': 0,
                        'overs': '0.0',
                        'runs': 0,
                        'wickets': 0,
                        'economy': 0.0,
                    },
                )
                if not is_wide and not is_no_ball:
                    bw_stat['legal_balls'] += 1
                bw_stat['runs'] += d.runs + d.extras
                if d.is_wicket:
                    bw_stat['wickets'] += 1
                lb = bw_stat['legal_balls']
                bw_stat['overs'] = f'{lb // 6}.{lb % 6}'
                bw_stat['economy'] = round((bw_stat['runs'] / lb) * 6, 2) if lb > 0 else 0.0

            if d.is_wicket:
                running_wickets += 1
                dismissed_name = (
                    (d.wicket_details or {}).get('batsman')
                    or (d.wicket_details or {}).get('batter')
                    or batter_name
                )
                dismissal_kind = (
                    (d.wicket_details or {}).get('kind')
                    or (d.wicket_details or {}).get('dismissal')
                    or 'out'
                )
                if dismissed_name and dismissed_name in batters:
                    batters[dismissed_name]['out'] = True
                    batters[dismissed_name]['dismissal'] = dismissal_kind
                fall_of_wickets.append({
                    'wicket_number': running_wickets,
                    'score': f'{running_score}/{running_wickets}',
                    'over_ball': f'{d.over_number}.{d.ball_number}',
                    'batsman': dismissed_name or None,
                    'bowler': bowler_name or None,
                    'dismissal': dismissal_kind,
                })

        batting_list = list(batters.values())
        bowling_list = [
            {k: v for k, v in bw.items() if k != 'legal_balls'}
            for bw in bowlers.values()
        ]
        top_scorer = max(batting_list, key=lambda x: (x['runs'], -x['balls']), default=None)
        best_bowler = max(bowling_list, key=lambda x: (x['wickets'], -x['runs']), default=None)

        scorecards.append({
            'innings_number': inn.innings_number,
            'batting_team': inn.batting_team,
            'bowling_team': inn.bowling_team,
            'total_runs': inn.total_runs,
            'wickets': inn.wickets,
            'overs': inn.overs,
            'run_rate': inn.run_rate,
            'extras': extras_total,
            'boundaries': {'fours': fours_total, 'sixes': sixes_total},
            'batting': batting_list,
            'bowling': bowling_list,
            'top_scorer': top_scorer,
            'top_wicket_taker': best_bowler if best_bowler and best_bowler['wickets'] > 0 else None,
            'fall_of_wickets': fall_of_wickets,
        })

    return scorecards, observed_by_team


def build_match_context(match) -> dict:
    """Assemble strictly stored Match, Lineups, Innings, Scorecards, Overs, and BallDelivery records."""
    innings_list = list(match.innings.order_by('innings_number', 'id'))
    all_deliveries = list(
        BallDelivery.objects.select_related('innings')
        .filter(match=match)
        .order_by('match_sequence', 'id')
    )
    overs_summary, wickets = _build_overs_and_wickets(all_deliveries)
    scorecards, observed_by_team = _build_scorecards_from_deliveries(innings_list, all_deliveries)
    recent_deliveries = all_deliveries[-MAX_CONTEXT_DELIVERIES:]

    current_scoreboard = None
    if match.current_innings_id is not None:
        current_inn = next(
            (inn for inn in innings_list if inn.id == match.current_innings_id),
            None,
        )
        if current_inn is not None:
            current_scoreboard = build_scoreboard_payload(match, current_inn)

    # Target calculation when 2nd innings is present
    target_info = None
    if len(innings_list) >= 2:
        inn1, inn2 = innings_list[0], innings_list[1]
        target = inn1.total_runs + 1
        target_info = {
            'target_runs': target,
            'chasing_team': inn2.batting_team,
            'current_runs': inn2.total_runs,
            'runs_needed': max(0, target - inn2.total_runs) if match.status != 'completed' else 0,
            'wickets_remaining': max(0, 10 - inn2.wickets),
        }

    # Latest active batsmen / bowler from last delivery
    latest_delivery = all_deliveries[-1] if all_deliveries else None
    current_participants = {
        'latest_batsman': latest_delivery.batsman or None if latest_delivery else None,
        'latest_bowler': latest_delivery.bowler or None if latest_delivery else None,
        'previous_over': overs_summary[-2] if len(overs_summary) >= 2 else (overs_summary[-1] if overs_summary else None),
    }

    raw_lineups = getattr(match, 'lineups', None) or {}
    team_a_lineup = _extract_team_lineup_block(raw_lineups, 'team_a', match.team_a, 'home')
    team_b_lineup = _extract_team_lineup_block(raw_lineups, 'team_b', match.team_b, 'away')
    team_a_lineup['observed_players_in_scorecard'] = sorted(observed_by_team.get(match.team_a, set()))
    team_b_lineup['observed_players_in_scorecard'] = sorted(observed_by_team.get(match.team_b, set()))

    highest_scoring_over = max(overs_summary, key=lambda o: o['runs'], default=None)

    return {
        'match': {
            'id': match.id,
            'name': f'{match.team_a} vs {match.team_b}',
            'team_a': match.team_a,
            'team_b': match.team_b,
            'status': match.status,
            'result': match.result,
            'venue': match.venue,
            'start_time': match.start_time.isoformat(),
            'data_source': 'krikbuzz_postgresql',
        },
        'teams_and_lineups': {
            match.team_a: team_a_lineup,
            match.team_b: team_b_lineup,
        },
        'current_scoreboard': current_scoreboard,
        'target_info': target_info,
        'current_participants': current_participants,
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
        'scorecards': scorecards,
        'overs_summary': overs_summary,
        'wickets': wickets,
        'analysis_facts': {
            'highest_scoring_over': highest_scoring_over,
            'wicket_overs': [o for o in overs_summary if o['wickets'] > 0],
        },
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
    }


def build_real_match_context(real_match: dict) -> dict:
    """Assemble structured context for a SportScore real match (scorecards, lineups if provided, balls if provided)."""
    home = real_match.get('home') or 'Home'
    away = real_match.get('away') or 'Away'
    scorecard_innings = (
        real_match.get('scorecard', {}).get('innings', [])
        if isinstance(real_match.get('scorecard'), dict)
        else []
    )

    observed_players: list[str] = []
    seen = set()
    formatted_scorecards = []
    for inn in scorecard_innings:
        if not isinstance(inn, dict):
            continue
        batting = inn.get('batting') or []
        bowling = inn.get('bowling') or []
        for b in batting:
            name = (b.get('name') or '').strip()
            if name and name not in seen and name.lower() != 'unknown':
                seen.add(name)
                observed_players.append(name)
        for bw in bowling:
            name = (bw.get('name') or '').strip()
            if name and name not in seen and name.lower() != 'unknown':
                seen.add(name)
                observed_players.append(name)

        top_scorer = max(
            batting,
            key=lambda x: (int(x.get('runs') or 0), -int(x.get('balls') or 0)),
            default=None,
        )
        top_bowler = max(
            bowling,
            key=lambda x: (int(x.get('wickets') or 0), -int(x.get('runs') or 0)),
            default=None,
        )
        not_out_batters = [b for b in batting if not b.get('out')]

        formatted_scorecards.append({
            'innings_number': inn.get('inning'),
            'batting_runs': inn.get('batting_runs'),
            'batting_balls': inn.get('batting_balls'),
            'extras': inn.get('extras'),
            'batting': batting,
            'bowling': bowling,
            'not_out_batters': not_out_batters,
            'top_scorer': top_scorer,
            'top_wicket_taker': (
                top_bowler if top_bowler and int(top_bowler.get('wickets') or 0) > 0 else None
            ),
        })

    raw_lineups = real_match.get('lineups')
    home_lineup = _extract_team_lineup_block(raw_lineups, 'team_a', home, 'home')
    away_lineup = _extract_team_lineup_block(raw_lineups, 'team_b', away, 'away')

    balls = (real_match.get('balls') or [])[-MAX_CONTEXT_DELIVERIES:]

    return {
        'match': {
            'slug': real_match.get('slug'),
            'name': f'{home} vs {away}',
            'team_a': home,
            'team_b': away,
            'status': real_match.get('status'),
            'status_text': real_match.get('status_text'),
            'result': real_match.get('result_text') or None,
            'winner': real_match.get('winner') or None,
            'competition': real_match.get('competition') or None,
            'venue': real_match.get('venue') or None,
            'venue_city': real_match.get('venue_city') or None,
            'start_time': real_match.get('time') or None,
            'data_source': 'SportScore',
        },
        'teams_and_lineups': {
            home: {**home_lineup, 'source_note': 'Provided by SportScore lineups if available'},
            away: {**away_lineup, 'source_note': 'Provided by SportScore lineups if available'},
            'observed_players_in_scorecard': observed_players,
        },
        'home_innings': real_match.get('home_innings') or [],
        'away_innings': real_match.get('away_innings') or [],
        'scorecards': formatted_scorecards,
        'deliveries': balls,
    }


def _build_ask_prompt(context_data: dict, question: str, history: list[dict] | None = None) -> str:
    history_block = ''
    if history:
        turns = [
            {'question': str(h.get('question', '')), 'answer': str(h.get('answer', ''))}
            for h in history
        ]
        history_block = f'\nConversation History for this Match (for follow-up pronouns/context):\n{json.dumps(turns)}\n'

    return (
        'You are a knowledgeable, factual cricket match assistant for Krikbuzz Live.\n'
        'Answer the user question accurately using ONLY the Match JSON and Conversation History below.\n\n'
        'INTENT & CRICKET KNOWLEDGE RULES:\n'
        '- First identify the user intent, including informal English and cricket shorthand '
        '(e.g., "what is the 11 of India" -> India Playing XI; "wk" -> wicketkeeper; "sr" -> strike rate; '
        '"econ" -> economy rate; "fow" -> fall of wickets; "rrr" -> required run rate; "best performer").\n'
        '- Use Conversation History for follow-up questions about the same match.\n'
        '- Use `teams_and_lineups` for Playing XI, captain, wicketkeeper, substitutes, and squads.\n'
        '- Use `scorecards`, `innings`, `current_scoreboard`, `target_info`, `current_participants`, '
        '`overs_summary`, `wickets`, `analysis_facts`, and `deliveries` for batting, bowling, comparisons, '
        'turning points, and match summaries.\n\n'
        'STRICT TRUTHFULNESS & LINEUP RULES:\n'
        '- NEVER invent player names, captains, wicketkeepers, substitutes, statistics, or match events not in the JSON.\n'
        '- Clearly distinguish `confirmed_playing_xi`, `squad`, and `predicted` lineups. Never present a `predicted` lineup or partial `observed_players_in_scorecard` as a confirmed full Playing XI.\n'
        '- If Playing XI / lineup data for a team has `lineup_status: "unavailable"` (or empty `playing_xi`), clearly explain that the lineup/Playing XI data has not been provided by the match data source. '
        'If `observed_players_in_scorecard` (or scorecard batters/bowlers) contains players who have participated so far, you may mention them separately as players recorded in the scorecard so far without claiming it is the complete Playing XI.\n'
        f'- If any other requested fact is genuinely absent from the JSON, state clearly that it is unavailable (e.g., "{UNAVAILABLE_ANSWER}").\n'
        '- Write clear, readable answers using short paragraphs and "- " bullet points for lists or comparisons.\n'
        '- Respond strictly as JSON: {"answer": "..."}\n\n'
        f'Match JSON:\n{json.dumps(context_data)}'
        f'{history_block}\n'
        f'Question: {json.dumps(question)}'
    )


def _ask_gemini_with_context(context_data: dict, question: str, history: list[dict] | None = None, timeout: float = 12.0) -> str:
    prompt = _build_ask_prompt(context_data, question, history=history)

    try:
        data = call_gemini_json(prompt, temperature=0.1, timeout=timeout)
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


def answer_match_question(
    match,
    question: str,
    *,
    history: list[dict] | None = None,
    timeout: float = 12.0,
) -> str:
    """Answer a fan's question about a PostgreSQL `Match` using stored match data and Gemini."""
    context_data = build_match_context(match)
    return _ask_gemini_with_context(context_data, question, history=history, timeout=timeout)


def answer_real_match_question(
    slug: str,
    question: str,
    *,
    history: list[dict] | None = None,
    timeout: float = 12.0,
) -> str:
    """Answer a fan's question about a SportScore real match using fetched provider details and Gemini."""
    try:
        detail_payload = get_real_match_detail(slug)
    except SportScoreServiceError as exc:
        raise AskMatchServiceUnavailableError(
            str(exc),
            code='provider_unavailable',
            http_status=exc.status_code,
        ) from exc

    context_data = build_real_match_context(detail_payload['match'])
    return _ask_gemini_with_context(context_data, question, history=history, timeout=timeout)
