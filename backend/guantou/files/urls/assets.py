from django.urls import path

from .. import asset_views, views

urlpatterns = [
    path("", views.files, name="managed-media-upload"),
    path("assets/", asset_views.asset_list, name="managed-media-list"),
    path(
        "assets/<uuid:asset_id>/",
        asset_views.asset_content,
        name="managed-media-content",
    ),
    path(
        "assets/<uuid:asset_id>/restore/",
        asset_views.asset_restore,
        name="managed-media-restore",
    ),
    path(
        "assets/<uuid:asset_id>/preview/",
        asset_views.asset_preview,
        name="managed-media-preview",
    ),
]
