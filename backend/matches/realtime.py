"""
Real-time WebSocket payload builders and channel-layer broadcasters for live matches.
"""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer


def match_group_name(match_id: int) -> str:
    """Return the Channels group name for a given match ID."""
    return f'match_{match_id}'


def build_scoreboard_payload(match, innings) -> dict:
    """Build a JSON-serializable scoreboard snapshot for a match and innings."""
    return {
        'match_id': match.id,
        'status': match.status,
        'current_innings_id': match.current_innings_id,
        'innings_id': innings.id,
        'innings_number': innings.innings_number,
        'batting_team': innings.batting_team,
        'bowling_team': innings.bowling_team,
        'total_runs': innings.total_runs,
        'wickets': innings.wickets,
        'legal_balls': innings.legal_balls,
        'overs': innings.overs,
        'run_rate': innings.run_rate,
    }


def build_ball_event_payload(delivery, match=None, innings=None) -> dict:
    """Build the standardized WebSocket ball broadcast event payload."""
    from matches.serializers import BallDeliverySerializer

    resolved_innings = innings or delivery.innings
    resolved_match = match or delivery.match
    scoreboard = delivery.scoreboard_snapshot or build_scoreboard_payload(
        resolved_match,
        resolved_innings,
    )

    return {
        'type': 'ball',
        'seq': delivery.match_sequence,
        'delivery': BallDeliverySerializer(delivery).data,
        'scoreboard': scoreboard,
    }


def broadcast_ball_event(match_id: int, payload: dict) -> None:
    """Broadcast a committed ball event to all WebSocket clients watching this match."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return

    async_to_sync(channel_layer.group_send)(
        match_group_name(match_id),
        {
            'type': 'match.ball',
            'payload': payload,
        },
    )


def build_match_status_event_payload(match, innings=None, *, result: str | None = None) -> dict:
    """Build a standardized WebSocket match status update event payload."""
    resolved_innings = innings or match.current_innings
    scoreboard = (
        build_scoreboard_payload(match, resolved_innings)
        if resolved_innings is not None
        else None
    )
    payload = {
        'type': 'match_status',
        'match_id': match.id,
        'status': match.status,
        'scoreboard': scoreboard,
    }
    if result:
        payload['result'] = result
    return payload


def broadcast_match_status_event(match_id: int, payload: dict) -> None:
    """Broadcast a committed match status change to all WebSocket clients watching this match."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return

    async_to_sync(channel_layer.group_send)(
        match_group_name(match_id),
        {
            'type': 'match.status',
            'payload': payload,
        },
    )


def broadcast_ball_commentary_event(match_id: int, payload: dict) -> None:
    """Broadcast asynchronous AI ball commentary updates to connected match viewers."""
    channel_layer = get_channel_layer()
    if channel_layer is None:
        return

    async_to_sync(channel_layer.group_send)(
        match_group_name(match_id),
        {
            'type': 'match.commentary',
            'payload': payload,
        },
    )
