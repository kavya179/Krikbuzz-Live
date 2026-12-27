"""
URL routing for predictions app (`/api/predictions/`).
"""

from django.urls import path

from config.views import make_placeholder_view
from predictions.views import GlobalLeaderboardView, MyPredictionSummaryView

urlpatterns = [
    path(
        '',
        make_placeholder_view('predictions', 'Predictions module foundation ready.'),
        name='predictions-root',
    ),
    path('leaderboard/', GlobalLeaderboardView.as_view(), name='global-leaderboard'),
    path('me/', MyPredictionSummaryView.as_view(), name='my-predictions-summary'),
]
