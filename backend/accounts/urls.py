from django.urls import path

from accounts import views

urlpatterns = [
    path("signup", views.signup),
    path("login", views.login_view),
    path("logout", views.logout_view),
    path("me", views.me),
]
