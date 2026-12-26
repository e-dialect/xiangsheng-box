from django.urls import path

from ..v2_signal_review import UsageSignalReviewView
from ..v2_views import (
    CurationActionViewSet,
    CurationTaskView,
    CurationView,
    CuratorApplicationViewSet,
    CuratorGrantViewSet,
    LegacyReviewCandidateViewSet,
)

urlpatterns = [
    path(
        "usage-signals/", UsageSignalReviewView.as_view(), name="curation-usage-signals"
    ),
    path("", CurationView.as_view(), name="curation"),
    path("tasks/", CurationTaskView.as_view(), name="curation-tasks"),
]


def register(router):
    router.register("curator-grants", CuratorGrantViewSet, basename="curator-grant")
    router.register(
        "curator-applications",
        CuratorApplicationViewSet,
        basename="curator-application",
    )
    router.register(
        "curation/actions",
        CurationActionViewSet,
        basename="curation-action",
    )
    router.register(
        "curation/legacy-candidates",
        LegacyReviewCandidateViewSet,
        basename="legacy-review-candidate",
    )
