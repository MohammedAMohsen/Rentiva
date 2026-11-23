from rest_framework.permissions import BasePermission

from .access import has_grant


class CanManageTeam(BasePermission):
    def has_permission(self, request, view):
        return has_grant(request.user, "team.manage")


class CanManageSettings(BasePermission):
    def has_permission(self, request, view):
        return has_grant(request.user, "settings.manage")


class CanManageCatalog(BasePermission):
    def has_permission(self, request, view):
        return has_grant(request.user, "catalog.manage")


class CanOperate(BasePermission):
    def has_permission(self, request, view):
        return has_grant(request.user, "operations")


class CanCloseEmergency(BasePermission):
    def has_permission(self, request, view):
        return has_grant(request.user, "operations.emergency_close")


class CanManageFinance(BasePermission):
    def has_permission(self, request, view):
        return has_grant(request.user, "finance")


class CanViewReports(BasePermission):
    def has_permission(self, request, view):
        return has_grant(request.user, "reports.view")


class CanExportFinance(BasePermission):
    def has_permission(self, request, view):
        return has_grant(request.user, "finance.export")
