from django.urls import path

from ..recording_media import recording_media
from ..views import open_file_url

urlpatterns = [
    path("recording-media/<uuid:asset_id>/", recording_media, name="recording-media"),
    path("<type>/<id>/<Y>/<M>/<D>/<X>", open_file_url),
]
