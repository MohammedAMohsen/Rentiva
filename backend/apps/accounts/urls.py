"""Account endpoints mounted under /api/<version>/. No public people routes."""

from django.urls import path

from . import views

urlpatterns = [
    path("google/", views.GoogleAuthAPIView.as_view(), name="google-auth"),
    path("profile/me/", views.PrivateProfileView.as_view(), name="profile-me"),
]
