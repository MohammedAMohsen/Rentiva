"""Account endpoints mounted under /api/<version>/. No public people routes."""

from django.urls import path

from . import views
from .staff_views import (
    InvitationAcceptView,
    InvitationListView,
    InvitationRevokeView,
    OperatingSettingsView,
    OperatingStatusView,
    TeamGrantView,
    TeamListView,
)

urlpatterns = [
    path("google/", views.GoogleAuthAPIView.as_view(), name="google-auth"),
    path("profile/me/", views.PrivateProfileView.as_view(), name="profile-me"),
    path("staff/team/", TeamListView.as_view(), name="staff-team"),
    path("staff/team/<int:user_id>/grants/", TeamGrantView.as_view(), name="staff-grants"),
    path("staff/team/invitations/", InvitationListView.as_view(), name="staff-invitations"),
    path(
        "staff/team/invitations/accept/", InvitationAcceptView.as_view(),
        name="staff-invite-accept",
    ),
    path(
        "staff/team/invitations/<uuid:invitation_id>/revoke/",
        InvitationRevokeView.as_view(), name="staff-invite-revoke",
    ),
    path("staff/settings/", OperatingSettingsView.as_view(), name="staff-settings"),
    path("operating-status/", OperatingStatusView.as_view(), name="operating-status"),
]
