"""
Shared Gemini REST API client for AI moderation, ball commentary, Ask the Match, and Cricket Quiz.
"""

import json
import urllib.error
import urllib.request

from django.conf import settings

GEMINI_ENDPOINT_TEMPLATE = (
    'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
)


class GeminiServiceError(Exception):
    """Raised when Gemini cannot be reached, is misconfigured, throttled, or returns invalid output."""

    def __init__(
        self,
        message: str,
        *,
        code: str = 'service_unavailable',
        http_status: int = 503,
    ):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


class GeminiSafetyBlockedError(Exception):
    """Raised when Gemini blocks content via safety filters."""


def _strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith('```'):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith('```'):
            lines = lines[1:]
        if lines and lines[-1].strip() == '```':
            lines = lines[:-1]
        cleaned = '\n'.join(lines).strip()
    return cleaned


def _handle_http_error(exc: urllib.error.HTTPError) -> GeminiServiceError:
    detail_msg = ''
    error_status = ''
    try:
        raw_err = exc.read().decode('utf-8', errors='replace')
        err_json = json.loads(raw_err) if raw_err else {}
        err_block = err_json.get('error') if isinstance(err_json, dict) else {}
        if isinstance(err_block, dict):
            detail_msg = str(err_block.get('message') or '')
            error_status = str(err_block.get('status') or '')
    except Exception:
        pass

    combined = f'{detail_msg} {error_status}'.lower()
    if exc.code == 429 or 'resource_exhausted' in combined or 'quota' in combined:
        return GeminiServiceError(
            'Gemini API quota limit exceeded. Please try again shortly.',
            code='quota_exceeded',
            http_status=429,
        )
    if exc.code in (400, 401, 403) and (
        'api key' in combined
        or 'api_key' in combined
        or 'permission_denied' in combined
        or 'unauthenticated' in combined
        or exc.code in (401, 403)
    ):
        return GeminiServiceError(
            'Gemini API key is invalid or unauthorized.',
            code='invalid_api_key',
            http_status=503,
        )
    return GeminiServiceError(
        f'Gemini API request failed (HTTP {exc.code}).',
        code='api_error',
        http_status=503,
    )


def call_gemini_json(
    prompt: str,
    *,
    temperature: float = 0.0,
    timeout: float = 5.0,
) -> dict:
    """
    Send `prompt` to Gemini `generateContent` requesting JSON output and return parsed JSON dict.
    """
    api_key = (getattr(settings, 'GEMINI_API_KEY', '') or '').strip()
    if not api_key:
        raise GeminiServiceError(
            'Gemini API key is not configured on the server.',
            code='missing_api_key',
            http_status=503,
        )

    model = (getattr(settings, 'GEMINI_MODEL', 'gemini-2.5-flash') or 'gemini-2.5-flash').strip()
    url = GEMINI_ENDPOINT_TEMPLATE.format(model=model)
    body = json.dumps({
        'contents': [
            {
                'parts': [{'text': prompt}],
            }
        ],
        'generationConfig': {
            'temperature': temperature,
            'responseMimeType': 'application/json',
        },
    }).encode('utf-8')

    request = urllib.request.Request(
        url,
        data=body,
        method='POST',
        headers={
            'Content-Type': 'application/json',
            'x-goog-api-key': api_key,
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_response = response.read().decode('utf-8')
    except urllib.error.HTTPError as exc:
        raise _handle_http_error(exc) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise GeminiServiceError(
            'Gemini service is currently unavailable.',
            code='service_unavailable',
            http_status=503,
        ) from exc

    try:
        payload = json.loads(raw_response)
    except (ValueError, TypeError) as exc:
        raise GeminiServiceError(
            'Gemini returned invalid JSON.',
            code='invalid_response',
            http_status=503,
        ) from exc

    if not isinstance(payload, dict):
        raise GeminiServiceError(
            'Gemini response is not a JSON object.',
            code='invalid_response',
            http_status=503,
        )

    prompt_feedback = payload.get('promptFeedback') or {}
    if prompt_feedback.get('blockReason'):
        raise GeminiSafetyBlockedError('Blocked by Gemini safety filter.')

    candidates = payload.get('candidates')
    if not isinstance(candidates, list) or not candidates:
        raise GeminiServiceError(
            'Gemini response missing candidates.',
            code='invalid_response',
            http_status=503,
        )

    candidate = candidates[0] or {}
    if candidate.get('finishReason') == 'SAFETY':
        raise GeminiSafetyBlockedError('Blocked by Gemini safety filter.')

    parts = ((candidate.get('content') or {}).get('parts')) or []
    if not parts or not isinstance(parts[0], dict) or 'text' not in parts[0]:
        raise GeminiServiceError(
            'Gemini response missing text part.',
            code='invalid_response',
            http_status=503,
        )

    try:
        parsed = json.loads(_strip_json_fences(str(parts[0]['text'])))
    except (ValueError, TypeError) as exc:
        raise GeminiServiceError(
            'Gemini output text is not valid JSON.',
            code='invalid_response',
            http_status=503,
        ) from exc

    if not isinstance(parsed, dict):
        raise GeminiServiceError(
            'Gemini JSON output must be an object.',
            code='invalid_response',
            http_status=503,
        )

    return parsed
