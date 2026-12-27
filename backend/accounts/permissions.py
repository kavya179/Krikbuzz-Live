"""
Server-side role permission classes for Krikbuzz Live.
"""

from rest_framework.permissions import BasePermission

from accounts.models import User


class IsAdminRole(BasePermission):
    """Allow access only to authenticated users with the admin role."""

    message = 'Admin privileges are required for this action.'

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role == User.Role.ADMIN
        )


class IsFanRole(BasePermission):
    """Allow access only to authenticated users with the fan role."""

    message = 'Fan privileges are required for this action.'

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role == User.Role.FAN
        )


class IsFanOrAdmin(BasePermission):
    """Allow access to authenticated users with fan or admin role."""

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user
            and user.is_authenticated
            and user.is_active
            and user.role in (User.Role.FAN, User.Role.ADMIN)
        )
