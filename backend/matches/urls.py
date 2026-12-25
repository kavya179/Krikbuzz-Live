"""
URL routing for matches app.
"""

from django.urls import path

from matches.views import (
    MatchBallsView,
    MatchDetailView,
    MatchInningsCreateView,
    MatchListCreateView,
)

urlpatterns = [
    path('', MatchListCreateView.as_view(), name='match-list-create'),
    path('<int:match_id>/', MatchDetailView.as_view(), name='match-detail'),
    path('<int:match_id>/innings/', MatchInningsCreateView.as_view(), name='match-innings-create'),
    path('<int:match_id>/balls/', MatchBallsView.as_view(), name='match-balls'),
]
