"""
Serializers for match fan chat messages.
"""

from rest_framework import serializers

from chat.models import ChatMessage


class ChatMessageSerializer(serializers.ModelSerializer):
    """Read serializer for persisted fan chat messages (never exposes sensitive user fields)."""

    user = serializers.SerializerMethodField()

    class Meta:
        model = ChatMessage
        fields = ('id', 'match', 'user', 'text', 'created_at')
        read_only_fields = fields

    def get_user(self, obj):
        return {
            'id': obj.user_id,
            'name': obj.user.name,
        }


class ChatMessageCreateSerializer(serializers.Serializer):
    """Serializer validating incoming fan chat messages."""

    text = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
        max_length=ChatMessage.MAX_TEXT_LENGTH,
        error_messages={
            'blank': 'Message cannot be empty.',
            'required': 'Message text is required.',
            'max_length': f'Message cannot exceed {ChatMessage.MAX_TEXT_LENGTH} characters.',
        },
    )

    def to_internal_value(self, data):
        if isinstance(data, dict) and 'text' not in data and 'message' in data:
            data = {**data, 'text': data['message']}
        return super().to_internal_value(data)

    def validate_text(self, value):
        if not isinstance(value, str) or not value.strip():
            raise serializers.ValidationError('Message cannot be empty.')
        return value.strip()
