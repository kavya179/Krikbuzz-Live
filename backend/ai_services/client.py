"""
Shared Gemini REST API client for AI moderation, ball commentary, and Ask the Match.
"""

import json
import urllib.error
import urllib.request

from django.conf import settings

GEMINI_ENDPOINT_TEMPLATE = (
    'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'
)


class GeminiServiceError(Exception):
    """Raised when Gemini cannot be reached, is unconfigured, or returns invalid output."""


class GeminiSafetyBlockedError(Exception):
    """Raised when Gemini blocks content via safety filters."""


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
        raise GeminiServiceError('Gemini API key is not configured.')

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
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        raise GeminiServiceError('Gemini service is currently unavailable.') from exc

    try:
        payload = json.loads(raw_response)
    except (ValueError, TypeError) as exc:
        raise GeminiServiceError('Gemini returned invalid JSON.') from exc

    if not isinstance(payload, dict):
        raise GeminiServiceError('Gemini response is not a JSON object.')

    prompt_feedback = payload.get('promptFeedback') or {}
    if prompt_feedback.get('blockReason'):
        raise GeminiSafetyBlockedError('Blocked by Gemini safety filter.')

    candidates = payload.get('candidates')
    if not isinstance(candidates, list) or not candidates:
        raise GeminiServiceError('Gemini response missing candidates.')

    candidate = candidates[0] or {}
    if candidate.get('finishReason') == 'SAFETY':
        raise GeminiSafetyBlockedError('Blocked by Gemini safety filter.')

    parts = ((candidate.get('content') or {}).get('parts')) or []
    if not parts or not isinstance(parts[0], dict) or 'text' not in parts[0]:
        raise GeminiServiceError('Gemini response missing text part.')

    try:
        parsed = json.loads(parts[0]['text'])
    except (ValueError, TypeError) as exc:
        raise GeminiServiceError('Gemini output text is not valid JSON.') from exc

    if not isinstance(parsed, dict):
        raise GeminiServiceError('Gemini JSON output must be an object.')

    return parsed
