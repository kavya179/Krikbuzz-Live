"""
URL routing for matches app.
"""

from django.urls import path

from ai_services.views import MatchAskView, MatchSummaryView, RealMatchAskView
from chat.views import MatchChatMessageView
from matches.views import (
    MatchBallsView,
    MatchDetailView,
    MatchInningsCreateView,
    MatchListCreateView,
    MatchSimulateView,
    RealMatchDetailView,
    RealMatchListView,
)
from predictions.views import (
    MatchDeliveryPredictionView,
    MatchLeaderboardView,
    MatchPredictionView,
)

urlpatterns = [
    path('', MatchListCreateView.as_view(), name='match-list-create'),
    path('real/', RealMatchListView.as_view(), name='real-match-list'),
    path('real/<slug:slug>/', RealMatchDetailView.as_view(), name='real-match-detail'),
    path('real/<slug:slug>/ask/', RealMatchAskView.as_view(), name='real-match-ask'),
    path('<int:match_id>/', MatchDetailView.as_view(), name='match-detail'),
    path('<int:match_id>/innings/', MatchInningsCreateView.as_view(), name='match-innings-create'),
    path('<int:match_id>/balls/', MatchBallsView.as_view(), name='match-balls'),
    path('<int:match_id>/balls', MatchBallsView.as_view()),
    path('<int:match_id>/simulate/', MatchSimulateView.as_view(), name='match-simulate'),
    path('<int:match_id>/simulate', MatchSimulateView.as_view()),
    path('<int:match_id>/predictions/', MatchPredictionView.as_view(), name='match-predictions'),
    path('<int:match_id>/predictions', MatchPredictionView.as_view()),
    path(
        '<int:match_id>/next-ball-predictions/',
        MatchDeliveryPredictionView.as_view(),
        name='match-next-ball-predictions',
    ),
    path('<int:match_id>/next-ball-predictions', MatchDeliveryPredictionView.as_view()),
    path('<int:match_id>/leaderboard/', MatchLeaderboardView.as_view(), name='match-leaderboard'),
    path('<int:match_id>/leaderboard', MatchLeaderboardView.as_view()),
    path('<int:match_id>/chat/', MatchChatMessageView.as_view(), name='match-chat'),
    path('<int:match_id>/chat', MatchChatMessageView.as_view()),
    path('<int:match_id>/ask/', MatchAskView.as_view(), name='match-ask'),
    path('<int:match_id>/ask', MatchAskView.as_view()),
    path('<int:match_id>/summary/', MatchSummaryView.as_view(), name='match-summary'),
]
