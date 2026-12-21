from django.urls import path
from . import article_words, views, translation, mine

urlpatterns = [
    path("mine/", mine.mine),
    path("translate/", translation.translate),
    path("legacy/<slug:kind>/<slug:key>/", views.legacy_destination),
    path("article-words/", article_words.words),
    path("article-words/playable/", article_words.playable),
    path("article-words/<int:pk>/", article_words.word),
    path("article-clips/<int:pk>/", article_words.clip),
    path("articles/", views.articles),
    path("articles/<int:pk>/", views.article),
    path("articles/<int:pk>/comments/", views.comments),
    path("articles/<int:pk>/like/", views.like),
    path("articles/<int:pk>/comments/<int:comment>/like/", views.like),
    path("corrections/", views.corrections),
    path("readings/", views.readings),
    path("expressions/", views.expressions),
    path("points/", views.points),
    path("points/events/", views.events),
    path("products/<int:pk>/redeem/", views.redeem),
]
