from django.urls import path

from .. import views
from ..comparison import compare_concept

urlpatterns = [
    path("expressions/", views.concept_expressions, name="concept-expressions"),
    path("compare/", compare_concept, name="concept-comparison"),
    path("relations/", views.concept_relations, name="concept-relations"),
    path(
        "recommendations/",
        views.concept_relations,
        {"recommend": True},
        name="concept-recommendations",
    ),
]
