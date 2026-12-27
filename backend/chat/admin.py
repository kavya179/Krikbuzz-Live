"""
Django admin registration for ChatMessage.
"""

from django.contrib import admin

from chat.models import ChatMessage


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ('id', 'match', 'user', 'text', 'created_at')
    list_filter = ('match',)
    search_fields = ('text', 'user__email', 'user__name')
