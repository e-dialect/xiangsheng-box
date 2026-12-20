from django.urls import include, path

from .. import views

# All four groups share the lexicon namespace. The two resource extensions
# must precede the root concepts and entries viewsets in config.urls.
app_name = "lexicon"
urlpatterns = [
    path("lexicon/", include("lexicon.urls.lookup")),
    path("concepts/<int:pk>/", include("lexicon.urls.concepts")),
    path("entries/<int:pk>/relations/", views.entry_relations, name="entry-relations"),
    path("lexicon/", include("lexicon.urls.catalogue")),
]
