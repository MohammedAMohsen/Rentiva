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


class CanManageUnits(BasePermission):
    def has_permission(self, request, view):
        return has_grant(request.user, "operations")


class CanManageFinance(BasePermission):
    def has_permission(self, request, view):
        return has_grant(request.user, "finance")
