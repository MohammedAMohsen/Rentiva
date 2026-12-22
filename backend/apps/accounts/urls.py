"""Account endpoints mounted under /api/<version>/. No public people routes."""

from django.urls import path

from . import views
from .portal_views import DashboardView, StaffCapabilitiesView
from .report_views import ReportExportView, ReportView
from .staff_portal_views import (
    StaffPortalLockView,
    StaffPortalOptionsView,
    StaffPortalStatusView,
    StaffPortalVerifyView,
)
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
    path("dashboard/", DashboardView.as_view(), name="customer-dashboard"),
    path("staff/me/", StaffCapabilitiesView.as_view(), name="staff-capabilities"),
    path("staff/verification/", StaffPortalStatusView.as_view(), name="staff-portal-status"),
    path(
        "staff/verification/options/", StaffPortalOptionsView.as_view(),
        name="staff-portal-options",
    ),
    path("staff/verification/verify/", StaffPortalVerifyView.as_view(), name="staff-portal-verify"),
    path("staff/verification/lock/", StaffPortalLockView.as_view(), name="staff-portal-lock"),
    path("staff/reports/", ReportView.as_view(), name="staff-reports"),
    path("staff/reports/export/", ReportExportView.as_view(), name="staff-report-export"),
    path("google/", views.GoogleAuthAPIView.as_view(), name="google-auth"),
    path("google/config/", views.GoogleSignInConfigView.as_view(), name="google-sign-in-config"),
    path("profile/me/", views.PrivateProfileView.as_view(), name="profile-me"),
    path("staff/team/", TeamListView.as_view(), name="staff-team"),
    path("staff/team/<int:user_id>/grants/", TeamGrantView.as_view(), name="staff-grants"),
    path("staff/team/invitations/", InvitationListView.as_view(), name="staff-invitations"),
    path(
        "staff/team/invitations/accept/",
        InvitationAcceptView.as_view(),
        name="staff-invite-accept",
    ),
    path(
        "staff/team/invitations/<uuid:invitation_id>/revoke/",
        InvitationRevokeView.as_view(),
        name="staff-invite-revoke",
    ),
    path("staff/settings/", OperatingSettingsView.as_view(), name="staff-settings"),
    path("operating-status/", OperatingStatusView.as_view(), name="operating-status"),
]
