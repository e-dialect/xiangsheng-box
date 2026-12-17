from django.urls import path
from . import views

urlpatterns = [
    path("start/", views.start),
    path("resume/", views.resume),
    path("submit/", views.submit),
    path("share/", views.share),
    path("reports/<slug:share_id>/", views.report),
    path("certificates/<str:number>/", views.certificate),
]
