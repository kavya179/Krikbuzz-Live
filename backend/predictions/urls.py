"""
URL routing for predictions app.
"""

from django.urls import path

from config.views import make_placeholder_view

urlpatterns = [
    path(
        '',
        make_placeholder_view('predictions', 'Predictions module foundation ready.'),
        name='predictions-root',
    ),
]
