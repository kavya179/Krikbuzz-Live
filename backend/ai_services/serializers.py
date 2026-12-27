"""
Serializers for Ask the Match endpoint (supports match questions and session follow-ups).
"""

from rest_framework import serializers


class AskHistoryTurnSerializer(serializers.Serializer):
    """Validates one prior Q&A turn in the same match conversation."""

    question = serializers.CharField(max_length=500, trim_whitespace=True)
    answer = serializers.CharField(max_length=4000, trim_whitespace=True)


class AskMatchSerializer(serializers.Serializer):
    """Validates incoming user questions and optional follow-up history for a match."""

    MAX_QUESTION_LENGTH = 500
    MAX_HISTORY_TURNS = 8

    question = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
        max_length=MAX_QUESTION_LENGTH,
        error_messages={
            'blank': 'Question cannot be empty.',
            'required': 'Question is required.',
            'max_length': f'Question cannot exceed {MAX_QUESTION_LENGTH} characters.',
        },
    )
    history = AskHistoryTurnSerializer(
        many=True,
        required=False,
        default=list,
    )

    def validate_question(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Question cannot be empty.')
        return cleaned

    def validate_history(self, value):
        if len(value) > self.MAX_HISTORY_TURNS:
            return value[-self.MAX_HISTORY_TURNS:]
        return value
