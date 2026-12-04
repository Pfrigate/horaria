from django.db import models


class Role(models.TextChoices):
    INSTITUTION_ADMIN = "INSTITUTION_ADMIN", "Administrador de institución"
    COORDINATOR = "COORDINATOR", "Coordinador"
    VIEWER = "VIEWER", "Consulta"


# SUPERADMIN no es un rol de membresía: es un atributo global del usuario (User.is_superadmin).
SUPERADMIN = "SUPERADMIN"

_RANK = {Role.VIEWER: 1, Role.COORDINATOR: 2, Role.INSTITUTION_ADMIN: 3, SUPERADMIN: 99}


def role_at_least(role: str | None, minimum: str) -> bool:
    return role is not None and _RANK.get(role, 0) >= _RANK[minimum]
