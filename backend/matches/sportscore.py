"""
SportScore Cricket API client, 60-second Django cache wrapper, and normalizers.
"""

from datetime import date as date_type
import json
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

SPORTSCORE_DEFAULT_BASE_URL = 'https://sportscore.com/api/v1'
SPORTSCORE_USER_AGENT = 'KrikbuzzLive/1.0'
SPORTSCORE_CACHE_TTL_SECONDS = 60
SPORTSCORE_TIMEOUT_SECONDS = 8
SPORTSCORE_ATTRIBUTION = 'Powered by SportScore'


class SportScoreServiceError(Exception):
    """Raised when the upstream SportScore API fails or returns an invalid payload."""

    def __init__(self, message: str, *, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


def _base_url() -> str:
    configured = getattr(settings, 'SPORTSCORE_API_BASE_URL', SPORTSCORE_DEFAULT_BASE_URL)
    return str(configured).rstrip('/')


def _fetch_sportscore_json(url: str, cache_key: str) -> dict:
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    request = urllib.request.Request(
        url,
        headers={
            'User-Agent': SPORTSCORE_USER_AGENT,
            'Accept': 'application/json',
        },
        method='GET',
    )

    try:
        with urllib.request.urlopen(request, timeout=SPORTSCORE_TIMEOUT_SECONDS) as response:
            raw_bytes = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise SportScoreServiceError(
                'Requested cricket match was not found on SportScore.',
                status_code=404,
            ) from exc
        raise SportScoreServiceError(
            f'SportScore API returned HTTP {exc.code}.',
            status_code=503,
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SportScoreServiceError(
            'Unable to reach SportScore live cricket service.',
            status_code=503,
        ) from exc

    try:
        payload = json.loads(raw_bytes.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, TypeError) as exc:
        raise SportScoreServiceError(
            'Invalid JSON received from SportScore service.',
            status_code=503,
        ) from exc

    if not isinstance(payload, dict):
        raise SportScoreServiceError(
            'Unexpected response format from SportScore service.',
            status_code=503,
        )

    cache.set(cache_key, payload, SPORTSCORE_CACHE_TTL_SECONDS)
    return payload


def extract_slug(raw_url: str | None) -> str:
    """Extract the match slug from a SportScore match URL path."""
    if not raw_url or not isinstance(raw_url, str):
        return ''
    parts = [part for part in raw_url.strip('/').split('/') if part]
    return parts[-1] if parts else ''


def normalize_status(raw_status: str | None) -> str:
    """Map SportScore status values onto Krikbuzz status categories."""
    value = str(raw_status or '').strip().lower()
    if value == 'live':
        return 'live'
    if value in ('finished', 'completed', 'ended'):
        return 'completed'
    return 'upcoming'


def _normalize_innings_list(innings_raw) -> list[dict]:
    if not isinstance(innings_raw, list):
        return []
    normalized = []
    for item in innings_raw:
        if not isinstance(item, dict):
            continue
        runs = item.get('runs')
        wickets = item.get('wickets')
        overs = item.get('overs')
        normalized.append({
            'runs': int(runs) if isinstance(runs, (int, float)) else 0,
            'wickets': int(wickets) if isinstance(wickets, (int, float)) else 0,
            'overs': str(overs) if overs is not None else '',
            'super_over': bool(item.get('super_over', False)),
        })
    return normalized


def normalize_sportscore_match(raw: dict) -> dict:
    """Normalize a SportScore match summary object into a consistent frontend-friendly shape."""
    raw_status = str(raw.get('status') or '').strip().lower()
    slug = extract_slug(raw.get('url')) or str(raw.get('slug') or raw.get('id') or '').strip()

    return {
        'slug': slug,
        'home': raw.get('home') or '',
        'away': raw.get('away') or '',
        'home_score': raw.get('home_score_text') or raw.get('home_score'),
        'away_score': raw.get('away_score_text') or raw.get('away_score'),
        'home_innings': _normalize_innings_list(raw.get('home_innings')),
        'away_innings': _normalize_innings_list(raw.get('away_innings')),
        'status': normalize_status(raw_status),
        'raw_status': raw_status,
        'status_text': raw.get('status_text') or '',
        'time': raw.get('time') or '',
        'competition': raw.get('competition') or '',
        'result_text': raw.get('result_text') or '',
        'winner': raw.get('winner') or '',
        'coverage_mlive': bool(raw.get('coverage_mlive', False)),
        'source': 'sportscore',
    }


def _extract_provider_balls(raw_match: dict) -> list[dict]:
    """
    Extract real ball-by-ball records ONLY when `cricket_commentary.innings` exists.
    Never fabricates missing deliveries.
    """
    commentary_block = raw_match.get('cricket_commentary')
    if not isinstance(commentary_block, dict):
        return []
    innings_list = commentary_block.get('innings')
    if not isinstance(innings_list, list):
        return []

    home_team = raw_match.get('home') or 'Home'
    away_team = raw_match.get('away') or 'Away'
    balls = []

    for inn in innings_list:
        if not isinstance(inn, dict):
            continue
        inning_num = inn.get('inning')
        side = str(inn.get('team') or '').lower()
        team_name = home_team if side == 'home' else away_team if side == 'away' else side
        overs_list = inn.get('overs')
        if not isinstance(overs_list, list):
            continue
        for over_item in overs_list:
            if not isinstance(over_item, dict):
                continue
            over_num = over_item.get('over')
            over_balls = over_item.get('balls')
            if not isinstance(over_balls, list):
                continue
            for idx, ball_item in enumerate(over_balls, start=1):
                if not isinstance(ball_item, dict):
                    continue
                balls.append({
                    'inning': inning_num,
                    'team': team_name,
                    'over': over_num,
                    'ball': ball_item.get('ball', idx),
                    'runs': ball_item.get('runs', 0),
                    'extra': ball_item.get('extra') or '',
                })

    return balls


def get_real_matches(
    *,
    date_str: str | None = None,
    status_filter: str | None = None,
) -> dict:
    """
    Fetch real cricket matches from SportScore (cached 60s) with optional date/status filters.
    """
    resolved_date = date_str or timezone.now().date().isoformat()
    base = _base_url()

    if status_filter == 'live':
        payload = _fetch_sportscore_json(
            f'{base}/cricket/live/',
            'sportscore:cricket:live',
        )
        raw_matches = payload.get('matches') or []
        matches = [normalize_sportscore_match(m) for m in raw_matches if isinstance(m, dict)]
        matches = [m for m in matches if m['slug']]
        return {
            'provider': 'SportScore',
            'attribution': SPORTSCORE_ATTRIBUTION,
            'date': payload.get('date') or resolved_date,
            'count': len(matches),
            'matches': matches,
        }

    if date_str is not None or status_filter in ('upcoming', 'completed'):
        payload = _fetch_sportscore_json(
            f'{base}/fixtures/?{urllib.parse.urlencode({"sport": "cricket", "date": resolved_date})}',
            f'sportscore:cricket:fixtures:{resolved_date}',
        )
        raw_matches = payload.get('matches') or []
        matches = [normalize_sportscore_match(m) for m in raw_matches if isinstance(m, dict)]
        matches = [m for m in matches if m['slug']]
        if status_filter:
            matches = [m for m in matches if m['status'] == status_filter]
        return {
            'provider': 'SportScore',
            'attribution': SPORTSCORE_ATTRIBUTION,
            'date': payload.get('date') or resolved_date,
            'count': len(matches),
            'matches': matches,
        }

    # Default 'all': merge live matches + today's fixtures, deduplicating by slug (live first).
    merged_by_slug: dict[str, dict] = {}
    errors: list[SportScoreServiceError] = []

    for key_url in (
        (f'{base}/cricket/live/', 'sportscore:cricket:live'),
        (
            f'{base}/fixtures/?{urllib.parse.urlencode({"sport": "cricket", "date": resolved_date})}',
            f'sportscore:cricket:fixtures:{resolved_date}',
        ),
    ):
        url, cache_key = key_url
        try:
            payload = _fetch_sportscore_json(url, cache_key)
        except SportScoreServiceError as exc:
            errors.append(exc)
            continue

        for raw_match in payload.get('matches') or []:
            if not isinstance(raw_match, dict):
                continue
            item = normalize_sportscore_match(raw_match)
            if item['slug'] and item['slug'] not in merged_by_slug:
                merged_by_slug[item['slug']] = item

    if len(errors) == 2 and not merged_by_slug:
        raise errors[0]

    matches = list(merged_by_slug.values())
    return {
        'provider': 'SportScore',
        'attribution': SPORTSCORE_ATTRIBUTION,
        'date': resolved_date,
        'count': len(matches),
        'matches': matches,
    }


def get_real_match_detail(slug: str) -> dict:
    """
    Fetch real cricket match details from SportScore by slug (cached 60s).
    Preserves only provider-supplied scorecard and ball-by-ball commentary.
    """
    cleaned_slug = slug.strip().strip('/')
    if not cleaned_slug:
        raise SportScoreServiceError('Match slug is required.', status_code=400)

    base = _base_url()
    query = urllib.parse.urlencode({'sport': 'cricket', 'slug': cleaned_slug})
    payload = _fetch_sportscore_json(
        f'{base}/match/?{query}',
        f'sportscore:cricket:match:{cleaned_slug}',
    )

    raw_match = payload.get('match')
    if not isinstance(raw_match, dict) or not raw_match.get('home'):
        raise SportScoreServiceError(
            'Match details were not found on SportScore.',
            status_code=404,
        )

    summary = normalize_sportscore_match(raw_match)
    if not summary['slug']:
        summary['slug'] = cleaned_slug

    scorecard = raw_match.get('scorecard')
    if not isinstance(scorecard, dict):
        scorecard = None

    balls = _extract_provider_balls(raw_match)

    detail = {
        **summary,
        'venue': raw_match.get('venue') or '',
        'venue_city': raw_match.get('venue_city') or '',
        'scorecard': scorecard,
        'balls': balls,
        'has_ball_by_ball': len(balls) > 0,
    }

    return {
        'provider': 'SportScore',
        'attribution': SPORTSCORE_ATTRIBUTION,
        'match': detail,
    }


def parse_iso_date(raw_date: str) -> str:
    """Validate YYYY-MM-DD date string or raise ValueError."""
    return date_type.fromisoformat(raw_date).isoformat()
