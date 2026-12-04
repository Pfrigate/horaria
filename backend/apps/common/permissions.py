from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.common.roles import Role, role_at_least


class InstitutionRolePermission(BasePermission):
    """Exige el rol mínimo de la vista en la institución resuelta.

    La vista define `read_role` (por defecto VIEWER) y `write_role` (por defecto COORDINATOR);
    `action_roles` permite afinar por acción.
    """

    def has_permission(self, request, view):
        role = getattr(request, "membership_role", None)
        action = getattr(view, "action", None)
        overrides = getattr(view, "action_roles", {}) or {}
        if action in overrides:
            needed = overrides[action]
        elif request.method in SAFE_METHODS:
            needed = getattr(view, "read_role", Role.VIEWER)
        else:
            needed = getattr(view, "write_role", Role.COORDINATOR)
        return role_at_least(role, needed)


class IsSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.is_superadmin)
