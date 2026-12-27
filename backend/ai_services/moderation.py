"""
AI-based content moderation using the Gemini API.
Fails safely (never approves unmoderated content) when the API is unavailable.
"""

from dataclasses import dataclass
import json
import urllib.request  # noqa: F401 - kept for direct module attribute compatibility

from ai_services.client import (
    GeminiSafetyBlockedError,
    GeminiServiceError,
    call_gemini_json,
)


class ModerationRejectedError(Exception):
    """Raised when a message is flagged as abusive or unsafe by moderation."""

    def __init__(self, reason: str = 'Message violates community guidelines.'):
        super().__init__(reason)
        self.reason = reason


class ModerationServiceUnavailableError(Exception):
    """Raised when Gemini moderation cannot be reached or returns an invalid response."""


@dataclass(frozen=True)
class ModerationResult:
    allowed: bool
    reason: str = ''


def _build_moderation_prompt(text: str) -> str:
    return (
        'You are a strict content moderator for a live cricket fan chat.\n'
        'Classify whether the following fan chat message is safe to publish.\n'
        'Reject hate speech, slurs, harassment, threats, explicit sexual content, '
        'severe profanity, or personal attacks.\n'
        'Allow normal sports banter, excitement, and team support.\n'
        'Respond strictly as JSON with keys "allowed" (boolean) and "reason" (short string).\n\n'
        f'Message: {json.dumps(text)}'
    )


def moderate_chat_message(text: str, timeout: float = 5.0) -> ModerationResult:
    """
    Moderate `text` using Gemini.

    Raises:
        ModerationRejectedError: if the message is abusive/unsafe.
        ModerationServiceUnavailableError: if Gemini is unconfigured, unreachable, or invalid.
    """
    try:
        decision = call_gemini_json(
            _build_moderation_prompt(text),
            temperature=0.0,
            timeout=timeout,
        )
    except GeminiSafetyBlockedError as exc:
        raise ModerationRejectedError('Message blocked by safety moderation.') from exc
    except GeminiServiceError as exc:
        raise ModerationServiceUnavailableError(
            'Content moderation service is currently unavailable.'
        ) from exc

    if not isinstance(decision.get('allowed'), bool):
        raise ModerationServiceUnavailableError(
            'Content moderation service returned an invalid response.'
        )

    result = ModerationResult(
        allowed=decision['allowed'],
        reason=str(decision.get('reason') or '').strip(),
    )

    if not result.allowed:
        raise ModerationRejectedError(
            result.reason or 'Message violates community guidelines.'
        )

    return result
