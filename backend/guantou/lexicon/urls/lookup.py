from django.urls import path

from .. import atlas, views
from ..accents import accents
from ..capabilities import capabilities
from ..reader import read_word_links
from ..word_cards import word_card
from ..written_forms import written_form

urlpatterns = [
    path("capabilities/", capabilities, name="capabilities"),
    path("reader/", read_word_links, name="reader"),
    path("forms/", written_form, name="written-form"),
    path("word-card.png", word_card, name="word-card"),
    path("places/", atlas.place_list, name="places"),
    path("accents/", accents, name="accents"),
    path("atlas/", atlas.atlas, name="atlas"),
    path("concepts/", views.concept_search, name="concept-search"),
    path(
        "concepts/by-code/<slug:code>/", views.concept_details, name="concept-by-code"
    ),
    path("concepts/<int:pk>/", views.concept_details, name="concept-details"),
]
