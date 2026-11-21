from django.urls import path

from .views import SessionEndView, SuggestionView

urlpatterns = [
    path("assistant/suggestions/", SuggestionView.as_view(), name="assistant-suggestions"),
    path("assistant/sessions/end/", SessionEndView.as_view(), name="assistant-session-end"),
]
