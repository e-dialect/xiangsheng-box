from django.urls import path

from . import views
from . import atlas
from .accents import accents
from .comparison import compare_concept
from .capabilities import capabilities
from .written_forms import written_form
from .word_cards import word_card
from .reader import read_word_links

app_name = "lexicon"
urlpatterns = [
    path("lexicon/capabilities/", capabilities, name="capabilities"),
    path("lexicon/reader/", read_word_links, name="reader"),
    path("lexicon/forms/", written_form, name="written-form"),
    path("lexicon/word-card.png", word_card, name="word-card"),
    path("lexicon/places/", atlas.place_list, name="places"),
    path("lexicon/accents/", accents, name="accents"),
    path("lexicon/atlas/", atlas.atlas, name="atlas"),
    path("lexicon/concepts/", views.concept_search, name="concept-search"),
    path(
        "lexicon/concepts/by-code/<slug:code>/",
        views.concept_details,
        name="concept-by-code",
    ),
    path("lexicon/concepts/<int:pk>/", views.concept_details, name="concept-details"),
    path(
        "concepts/<int:pk>/expressions/",
        views.concept_expressions,
        name="concept-expressions",
    ),
    path(
        "concepts/<int:pk>/compare/",
        compare_concept,
        name="concept-comparison",
    ),
    path(
        "concepts/<int:pk>/relations/",
        views.concept_relations,
        name="concept-relations",
    ),
    path(
        "concepts/<int:pk>/recommendations/",
        views.concept_relations,
        {"recommend": True},
        name="concept-recommendations",
    ),
    path("entries/<int:pk>/relations/", views.entry_relations, name="entry-relations"),
    path("lexicon/sources/", views.source_list, name="sources"),
    path("lexicon/sources/<int:pk>/", views.source_detail, name="source-detail"),
    path("lexicon/topics/", views.topic_list, name="topics"),
    path("lexicon/topics/<int:pk>/", views.topic_detail, name="topic-detail"),
]
