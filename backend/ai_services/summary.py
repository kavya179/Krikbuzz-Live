"""
Gemini-powered AI Match Summary service with state-keyed Django caching.
"""

import json

from django.core.cache import cache
from django.utils import timezone

from ai_services.ask import build_match_context
from ai_services.client import (
    GeminiSafetyBlockedError,
    GeminiServiceError,
    call_gemini_json,
)
from matches.models import BallDelivery

MATCH_SUMMARY_CACHE_TTL_SECONDS = 3600


class MatchSummaryServiceError(Exception):
    """Raised when Gemini match summary generation fails."""

    def __init__(
        self,
        message: str = 'AI match summary is temporarily unavailable.',
        *,
        code: str = 'service_unavailable',
        http_status: int = 503,
    ):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def _build_summary_prompt(context_data: dict) -> str:
    return (
        'You are a factual cricket analyst writing a match summary strictly from stored match JSON.\n'
        'STRICT RULES:\n'
        '- Use ONLY facts present in the JSON below.\n'
        '- NEVER invent player names, individual batting/bowling stats, or match events not present in the JSON.\n'
        '- Respond strictly as JSON with these exact keys:\n'
        '{\n'
        '  "innings_overview": "Concise overview of current/completed innings scores, overs, and run rates.",\n'
        '  "batting_performance": "Team batting totals, boundaries, and extras observed in the JSON.",\n'
        '  "bowling_performance": "Wickets taken, economy/run rate, and disciplined/expensive overs from overs_summary.",\n'
        '  "important_wickets": "Summary of wickets listed in wickets (or state none have fallen yet).",\n'
        '  "match_situation": "Current match status and equation/position strictly from stored scores.",\n'
        '  "highlights": ["Highlight 1", "Highlight 2", "Highlight 3"]\n'
        '}\n\n'
        f'Stored Match JSON:\n{json.dumps(context_data)}'
    )


def _validate_summary_payload(data: dict) -> dict:
    required_keys = (
        'innings_overview',
        'batting_performance',
        'bowling_performance',
        'important_wickets',
        'match_situation',
    )
    cleaned = {}
    for key in required_keys:
        val = str(data.get(key) or '').strip()
        if not val:
            raise MatchSummaryServiceError(
                f'Gemini summary response missing "{key}".',
                code='invalid_response',
                http_status=503,
            )
        cleaned[key] = val

    raw_highlights = data.get('highlights')
    if not isinstance(raw_highlights, list):
        raise MatchSummaryServiceError(
            'Gemini summary response missing highlights list.',
            code='invalid_response',
            http_status=503,
        )
    highlights = [str(item).strip() for item in raw_highlights if str(item).strip()][:3]
    if not highlights:
        raise MatchSummaryServiceError(
            'Gemini summary response returned empty highlights.',
            code='invalid_response',
            http_status=503,
        )
    cleaned['highlights'] = highlights
    return cleaned


def get_or_generate_match_summary(match, *, force_refresh: bool = False, timeout: float = 12.0) -> dict:
    """
    Return a cached or freshly generated AI summary for `match`.

    - Returns `available: False` without calling Gemini when the match has zero recorded deliveries.
    - Keyed by `(match.id, latest_seq, match.status)` so it reuses cached summaries when match
      data has not changed and automatically refreshes when new deliveries arrive.
    """
    latest_seq = (
        BallDelivery.objects.filter(match=match)
        .order_by('-match_sequence')
        .values_list('match_sequence', flat=True)
        .first()
    ) or 0

    if latest_seq == 0:
        return {
            'match_id': match.id,
            'available': False,
            'reason': 'Insufficient match data yet. AI Match Summary becomes available once deliveries are recorded.',
            'cached': False,
            'latest_seq': 0,
            'summary': None,
        }

    cache_key = f'ai_match_summary:v1:match:{match.id}:seq:{latest_seq}:status:{match.status}'
    cached_entry = cache.get(cache_key)
    if cached_entry is not None:
        return {
            **cached_entry,
            'cached': True,
        }

    # Note: Even when `force_refresh=True`, a cache hit for the exact same (latest_seq, status)
    # is reused above so repeated clicks without new match data do not waste Gemini requests.
    context_data = build_match_context(match)
    prompt = _build_summary_prompt(context_data)

    try:
        raw = call_gemini_json(prompt, temperature=0.2, timeout=timeout)
    except GeminiSafetyBlockedError as exc:
        raise MatchSummaryServiceError(
            'AI match summary could not be generated safely.',
            code='safety_blocked',
            http_status=503,
        ) from exc
    except GeminiServiceError as exc:
        raise MatchSummaryServiceError(
            str(exc) or 'AI match summary is temporarily unavailable.',
            code=exc.code,
            http_status=exc.http_status,
        ) from exc

    summary_data = _validate_summary_payload(raw)
    result = {
        'match_id': match.id,
        'available': True,
        'cached': False,
        'latest_seq': latest_seq,
        'generated_at': timezone.now().isoformat(),
        'summary': summary_data,
    }
    cache.set(cache_key, result, MATCH_SUMMARY_CACHE_TTL_SECONDS)
    return result
