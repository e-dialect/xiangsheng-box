from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    DecorationItemViewSet,
    ThemeApplyView,
    ThemeCollectDetailView,
    ThemeCollectView,
    ThemeConfigView,
    ThemeEntitlementView,
    ThemeEventView,
    ThemeItemViewSet,
    ThemeMixDetailView,
    ThemeMixView,
)

router = DefaultRouter()
router.register("themes", ThemeItemViewSet, basename="theme")
router.register("decorations", DecorationItemViewSet, basename="decoration")

account_patterns = [
    path("config/", ThemeConfigView.as_view()),
    path("apply/", ThemeApplyView.as_view()),
    path("collects/", ThemeCollectView.as_view()),
    path("collects/<slug:item_id>/", ThemeCollectDetailView.as_view()),
    path("mixes/", ThemeMixView.as_view()),
    path("mixes/<slug:mix_id>/", ThemeMixDetailView.as_view()),
    path("events/", ThemeEventView.as_view()),
    path("entitlement/", ThemeEntitlementView.as_view()),
]

urlpatterns = router.urls + [
    path("users/theme/", include(account_patterns)),
]
