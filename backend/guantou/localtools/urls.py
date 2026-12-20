from django.urls import path

from . import accent_speech, city_speech
from .views import LocalToolPacks

urlpatterns = [
    path("", LocalToolPacks.as_view(), name="local-tool-packs"),
    path("accent-speech/", accent_speech.accent_speech, name="accent-speech"),
    path(
        "accent-speech/check/",
        accent_speech.accent_speech_check,
        name="accent-speech-check",
    ),
    path(
        "accent-speech/<uuid:ticket>.wav",
        accent_speech.playback,
        name="accent-speech-audio",
    ),
    path("city-speech/", city_speech.city_speech, name="city-speech"),
    path("city-speech/check/", city_speech.city_speech_check, name="city-speech-check"),
    path(
        "city-speech/<uuid:ticket>.mp3", city_speech.playback, name="city-speech-audio"
    ),
]
