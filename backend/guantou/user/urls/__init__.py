from django.urls import include, path

from .. import views

# Both prefixes expose the same account actions. Login-only endpoints stay
# outside the two account namespaces, before the shared login aliases.
urlpatterns = [
    path("users/", include("user.urls.accounts", namespace="users")),
    path("login/", include("user.urls.login")),
    path("login/", include("user.urls.accounts", namespace="login")),
    path("users", views.router_users),
    path("login", views.login),
]
