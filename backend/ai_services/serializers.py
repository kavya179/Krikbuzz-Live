"""
Serializers for Ask the Match endpoint.
"""

from rest_framework import serializers


class AskMatchSerializer(serializers.Serializer):
    """Validates incoming user questions for a match."""

    MAX_QUESTION_LENGTH = 500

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

    def validate_question(self, value):
        cleaned = value.strip()
        if not cleaned:
            raise serializers.ValidationError('Question cannot be empty.')
        return cleaned
