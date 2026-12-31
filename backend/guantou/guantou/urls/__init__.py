from django.urls import include, path
from rest_framework.routers import DefaultRouter

from ..restoration import (
    CollectionViewSet,
    EntryCommentViewSet,
    RecordingCommentViewSet,
)
from ..v2_suggestions import EntrySuggestions, SuggestionQueue, SuggestionReview
from ..usage_signals import UsageSignalView
from ..v2_views import DialectCircleViewSet, DialectViewSet, MyContributionHistoryView
from . import curation, entries, recordings

# A single ordered registry keeps one API root, format suffixes and the
# registration list consumed by the OpenAPI contract check.
router = DefaultRouter()
router.register("entry-comments", EntryCommentViewSet, basename="entry-comment")
router.register("collections", CollectionViewSet, basename="collection")
router.register(
    "recording-comments", RecordingCommentViewSet, basename="recording-comment"
)
router.register("dialects", DialectViewSet, basename="dialect")
router.register("circles", DialectCircleViewSet, basename="circle")
entries.register(router)
recordings.register(router)
curation.register(router)

urlpatterns = [
    path(
        "entries/<int:entry_id>/suggestions/",
        EntrySuggestions.as_view(),
        name="entry-suggestions",
    ),
    path("curation/suggestions/", SuggestionQueue.as_view(), name="suggestion-queue"),
    path(
        "curation/suggestions/<str:kind>/<int:pk>/",
        SuggestionReview.as_view(),
        name="suggestion-review",
    ),
    path("usage-signals/", UsageSignalView.as_view(), name="usage-signals"),
    path("curation/", include(curation.urlpatterns)),
    path(
        "contributions/me/",
        MyContributionHistoryView.as_view(),
        name="my-contribution-history",
    ),
    path("", include(router.urls)),
]
