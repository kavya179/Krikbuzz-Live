"""
SportScore Cricket API client, 60-second Django cache wrapper, and normalizers.
"""

from datetime import date as date_type
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

SPORTSCORE_DEFAULT_BASE_URL = 'https://sportscore.com/api/v1'
SPORTSCORE_USER_AGENT = 'KrikbuzzLive/1.0'
SPORTSCORE_CACHE_TTL_SECONDS = 60
SPORTSCORE_STALE_TTL_SECONDS = 300
SPORTSCORE_TIMEOUT_SECONDS = 15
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

    stale_key = f'{cache_key}:stale'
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
        logger.warning('SportScore HTTP %s on %s', exc.code, cache_key)
        stale = cache.get(stale_key)
        if stale is not None:
            return {**stale, '_stale': True}
        if exc.code == 429:
            raise SportScoreServiceError(
                'SportScore API rate limit reached. Please retry shortly.',
                status_code=429,
            ) from exc
        raise SportScoreServiceError(
            f'SportScore API returned HTTP {exc.code}.',
            status_code=503,
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning('SportScore network/timeout error on %s: %s', cache_key, type(exc).__name__)
        stale = cache.get(stale_key)
        if stale is not None:
            return {**stale, '_stale': True}
        raise SportScoreServiceError(
            'Unable to reach SportScore live cricket service.',
            status_code=503,
        ) from exc

    try:
        payload = json.loads(raw_bytes.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, TypeError) as exc:
        logger.warning('SportScore invalid JSON on %s', cache_key)
        raise SportScoreServiceError(
            'Invalid JSON received from SportScore service.',
            status_code=503,
        ) from exc

    if not isinstance(payload, dict):
        raise SportScoreServiceError(
            'Unexpected response format from SportScore service.',
            status_code=503,
        )

    payload_with_meta = {**payload, '_fetched_at': timezone.now().isoformat(), '_stale': False}
    cache.set(cache_key, payload_with_meta, SPORTSCORE_CACHE_TTL_SECONDS)
    cache.set(stale_key, payload_with_meta, SPORTSCORE_STALE_TTL_SECONDS)
    return payload_with_meta


def extract_slug(raw_url: str | None) -> str:
    """Extract the match slug from a SportScore match URL path."""
    if not raw_url or not isinstance(raw_url, str):
        return ''
    parts = [part for part in raw_url.strip('/').split('/') if part]
    return parts[-1] if parts else ''


def normalize_status(raw_status: str | None) -> str:
    """Map SportScore status values onto Krikbuzz status categories."""
    value = str(raw_status or '').strip().lower()
    if value in ('live', 'inprogress'):
        return 'live'
    if value in ('finished', 'completed', 'ended'):
        return 'completed'
    return 'upcoming'


def _overs_to_balls(overs_str: str) -> int:
    text = str(overs_str or '').strip()
    if not text:
        return 0
    try:
        if '.' in text:
            whole_str, part_str = text.split('.', 1)
            whole = int(whole_str or '0')
            balls_part = int(part_str[:1] or '0')
            return max(0, whole * 6 + min(balls_part, 5))
        return max(0, int(float(text)) * 6)
    except (TypeError, ValueError):
        return 0


def _calculate_run_rate(runs: int, overs_str: str) -> float:
    balls = _overs_to_balls(overs_str)
    if balls <= 0:
        return 0.0
    return round((runs / balls) * 6, 2)


def _clean_score_text(value, innings_list: list[dict] | None = None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text in ('-', '--', 'N/A'):
        return None
    if text in ('0/0', '0') and (
        not innings_list or not any(_is_meaningful_innings(i) for i in innings_list)
    ):
        return None
    return text


def _is_meaningful_innings(inn: dict) -> bool:
    overs = str(inn.get('overs') or '').strip()
    return (
        int(inn.get('runs') or 0) > 0
        or int(inn.get('wickets') or 0) > 0
        or (overs not in ('', '0', '0.0'))
    )


def _normalize_innings_list(innings_raw) -> list[dict]:
    if not isinstance(innings_raw, list):
        return []
    normalized = []
    for item in innings_raw:
        if not isinstance(item, dict):
            continue
        runs = int(item['runs']) if isinstance(item.get('runs'), (int, float)) else 0
        wickets = int(item['wickets']) if isinstance(item.get('wickets'), (int, float)) else 0
        overs_raw = item.get('overs')
        overs = str(overs_raw).strip() if overs_raw is not None else ''
        normalized.append({
            'runs': runs,
            'wickets': wickets,
            'overs': overs,
            'run_rate': _calculate_run_rate(runs, overs),
            'super_over': bool(item.get('super_over', False)),
        })
    return normalized


def normalize_sportscore_match(raw: dict) -> dict:
    """Normalize a SportScore match summary object into a consistent frontend-friendly shape."""
    raw_status = str(raw.get('status') or '').strip().lower()
    status_norm = normalize_status(raw_status)
    status_text = str(raw.get('status_text') or '').strip()
    slug = extract_slug(raw.get('url')) or str(raw.get('slug') or raw.get('id') or '').strip()

    home_name = raw.get('home') or ''
    away_name = raw.get('away') or ''
    home_innings = _normalize_innings_list(raw.get('home_innings'))
    away_innings = _normalize_innings_list(raw.get('away_innings'))
    home_score = _clean_score_text(raw.get('home_score_text') or raw.get('home_score'), home_innings)
    away_score = _clean_score_text(raw.get('away_score_text') or raw.get('away_score'), away_innings)

    # Fallback to `cricket.home` / `cricket.away` when `home_innings`/`away_innings` are absent
    cricket_block = raw.get('cricket')
    if isinstance(cricket_block, dict):
        if not home_innings and isinstance(cricket_block.get('home'), dict):
            ch = cricket_block['home']
            if ch.get('runs') is not None or ch.get('overs') is not None:
                home_innings = _normalize_innings_list([ch])
        if not away_innings and isinstance(cricket_block.get('away'), dict):
            ca = cricket_block['away']
            if ca.get('runs') is not None or ca.get('overs') is not None:
                away_innings = _normalize_innings_list([ca])

    has_meaningful_home = any(_is_meaningful_innings(i) for i in home_innings)
    has_meaningful_away = any(_is_meaningful_innings(i) for i in away_innings)
    score_available = bool(
        has_meaningful_home or has_meaningful_away or home_score or away_score
    )

    # Identify active batting side and innings stats when live/completed
    current_innings = None
    lower_status_text = status_text.lower()
    active_side = None
    if '(away)' in lower_status_text and away_innings:
        active_side = 'away'
    elif '(home)' in lower_status_text and home_innings:
        active_side = 'home'
    elif has_meaningful_away and not has_meaningful_home:
        active_side = 'away'
    elif has_meaningful_home and has_meaningful_away:
        active_side = 'away' if len(away_innings) >= len(home_innings) else 'home'
    elif has_meaningful_home:
        active_side = 'home'

    if active_side == 'home' and home_innings:
        latest = home_innings[-1]
        current_innings = {
            'side': 'home',
            'batting_team': home_name,
            **latest,
        }
    elif active_side == 'away' and away_innings:
        latest = away_innings[-1]
        current_innings = {
            'side': 'away',
            'batting_team': away_name,
            **latest,
        }

    return {
        'slug': slug,
        'provider_id': str(raw.get('id') or '').strip() or slug,
        'home': home_name,
        'away': away_name,
        'home_logo': raw.get('home_logo') or '',
        'away_logo': raw.get('away_logo') or '',
        'competition_logo': raw.get('competition_logo') or '',
        'home_score': home_score,
        'away_score': away_score,
        'home_innings': home_innings,
        'away_innings': away_innings,
        'current_innings': current_innings,
        'score_available': score_available,
        'status': status_norm,
        'raw_status': raw_status,
        'status_text': status_text,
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
            'fetched_at': payload.get('_fetched_at') or timezone.now().isoformat(),
            'stale': bool(payload.get('_stale', False)),
            'count': len(matches),
            'matches': matches,
        }

    # For `live` or `all`: query `/cricket/live/` plus today's `/fixtures/` so live matches
    # don't intermittently vanish when one upstream endpoint lags, and strictly filter statuses.
    merged_by_slug: dict[str, dict] = {}
    errors: list[SportScoreServiceError] = []
    fetched_at = None
    any_stale = False

    sources = [(f'{base}/cricket/live/', 'sportscore:cricket:live')]
    if status_filter != 'live':
        sources.append((
            f'{base}/fixtures/?{urllib.parse.urlencode({"sport": "cricket", "date": resolved_date})}',
            f'sportscore:cricket:fixtures:{resolved_date}',
        ))

    for url, cache_key in sources:
        try:
            payload = _fetch_sportscore_json(url, cache_key)
        except SportScoreServiceError as exc:
            errors.append(exc)
            continue

        if fetched_at is None:
            fetched_at = payload.get('_fetched_at')
        if payload.get('_stale'):
            any_stale = True

        for raw_match in payload.get('matches') or []:
            if not isinstance(raw_match, dict):
                continue
            item = normalize_sportscore_match(raw_match)
            if item['slug'] and item['slug'] not in merged_by_slug:
                merged_by_slug[item['slug']] = item

    # If `live` filter yielded 0 matches or `/cricket/live/` errored, check today's fixtures for live items too
    if status_filter == 'live' and not any(m['status'] == 'live' for m in merged_by_slug.values()):
        try:
            fix_payload = _fetch_sportscore_json(
                f'{base}/fixtures/?{urllib.parse.urlencode({"sport": "cricket", "date": resolved_date})}',
                f'sportscore:cricket:fixtures:{resolved_date}',
            )
            if fetched_at is None:
                fetched_at = fix_payload.get('_fetched_at')
            for raw_match in fix_payload.get('matches') or []:
                if not isinstance(raw_match, dict):
                    continue
                item = normalize_sportscore_match(raw_match)
                if item['slug'] and item['status'] == 'live' and item['slug'] not in merged_by_slug:
                    merged_by_slug[item['slug']] = item
        except SportScoreServiceError as exc:
            errors.append(exc)

    if not merged_by_slug and errors and len(errors) >= len(sources):
        raise errors[0]

    matches = list(merged_by_slug.values())
    if status_filter == 'live':
        matches = [m for m in matches if m['status'] == 'live']

    return {
        'provider': 'SportScore',
        'attribution': SPORTSCORE_ATTRIBUTION,
        'date': resolved_date,
        'fetched_at': fetched_at or timezone.now().isoformat(),
        'stale': any_stale,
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

    raw_lineups = raw_match.get('lineups')
    lineups = raw_lineups if isinstance(raw_lineups, (dict, list)) and raw_lineups else None

    balls = _extract_provider_balls(raw_match)

    raw_stats = raw_match.get('stats')
    stats = raw_stats if isinstance(raw_stats, (list, dict)) and raw_stats else []

    detail = {
        **summary,
        'venue': raw_match.get('venue') or '',
        'venue_city': raw_match.get('venue_city') or '',
        'lineups': lineups,
        'scorecard': scorecard,
        'stats': stats,
        'balls': balls,
        'has_ball_by_ball': len(balls) > 0,
    }

    return {
        'provider': 'SportScore',
        'attribution': SPORTSCORE_ATTRIBUTION,
        'fetched_at': payload.get('_fetched_at') or timezone.now().isoformat(),
        'stale': bool(payload.get('_stale', False)),
        'match': detail,
    }


def parse_iso_date(raw_date: str) -> str:
    """Validate YYYY-MM-DD date string or raise ValueError."""
    return date_type.fromisoformat(raw_date).isoformat()
