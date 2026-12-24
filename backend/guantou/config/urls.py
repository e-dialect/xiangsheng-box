from django.conf import settings
from django.contrib import admin
from django.contrib.staticfiles import views as staticfiles_views
from django.urls import include, path

from audit import visits

urlpatterns = [
    path("visitor-sessions/", visits.StartVisit.as_view()),
    path("visitor-sessions/claim/", visits.ClaimVisit.as_view()),
    path("visitor-sessions/end/", visits.EndVisit.as_view()),
    path("activity/", visits.ActivityMarker.as_view()),
    path("activity/me/", visits.MyActivity.as_view()),
    path("admin/", admin.site.urls),
    path("exams/", include("exams.urls")),
    path("heritage/", include("heritage.urls")),
    path("", include("lexicon.urls")),
    path("", include("guantou.urls")),
    path("", include("themes.urls")),
    path("", include("productanalytics.urls")),
    path("local-tools/", include("localtools.urls")),
    path("", include("user.urls")),
    path("announcements", include("announcements.urls", namespace="announcements")),
    path("site-settings/", include("siteconfig.urls", namespace="siteconfig")),
    path("files/", include("files.urls.assets")),
    path("files", include("files.urls", namespace="files")),
    path("notifications", include("inbox.urls", namespace="inbox")),
    # Keep the broad file-key matcher after the managed endpoints.
    path("files/", include("files.urls.downloads")),
]

# Test and development deployments intentionally support Django's built-in
# server. Serve app-provided admin assets even when DEBUG stays disabled; real
# production deployments must serve STATIC_ROOT through their web server.
if settings.ENVIRONMENT != "production":
    urlpatterns.insert(
        0,
        path(
            "static/<path:path>",
            staticfiles_views.serve,
            {"insecure": True},
        ),
    )
