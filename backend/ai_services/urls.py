"""
URL routing for AI services app (Gemini integration planned in later phase).
"""

from django.urls import path

from config.views import make_placeholder_view

urlpatterns = [
    path(
        '',
        make_placeholder_view('ai_services', 'AI services module foundation ready.'),
        name='ai-services-root',
    ),
]
