from zoneinfo import available_timezones

from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User
from apps.common.exceptions import Conflict
from apps.common.roles import Role
from apps.institutions.models import Institution, InstitutionMembership
from apps.licensing.services import LicenseValidationService, assign_demo_license, license_guard


def create_institution(*, owner: User, data: dict, enforce_owner_limit: bool = True) -> Institution:
    """Crea la institución, hace al usuario INSTITUTION_ADMIN y le asigna licencia DEMO."""
    tz = data.get("timezone")
    if tz and tz not in available_timezones():
        raise ValidationError({"timezone": "Zona horaria no válida."})
    with transaction.atomic():
        if enforce_owner_limit and not owner.is_superadmin:
            LicenseValidationService.check_owner_institutions(owner)
        if Institution.objects.filter(code=data["code"]).exists():
            raise ValidationError({"code": "Ya existe una institución con este código."})
        inst = Institution.objects.create(**data)
        InstitutionMembership.objects.create(institution=inst, user=owner, role=Role.INSTITUTION_ADMIN)
        assign_demo_license(inst)
    return inst


class LastAdmin(Conflict):
    code = "LAST_INSTITUTION_ADMIN"
    default_message = "La institución debe conservar al menos un INSTITUTION_ADMIN activo."


def _would_remove_last_admin(membership, *, new_role=None, new_active=None) -> bool:
    if membership.role != Role.INSTITUTION_ADMIN or not membership.is_active:
        return False
    demoted = new_role is not None and new_role != Role.INSTITUTION_ADMIN
    deactivated = new_active is False
    if not (demoted or deactivated):
        return False
    others = InstitutionMembership.objects.filter(
        institution=membership.institution, role=Role.INSTITUTION_ADMIN, is_active=True
    ).exclude(pk=membership.pk)
    return not others.exists()


def add_member(*, institution, user: User, role: str) -> InstitutionMembership:
    """Alta de un usuario existente en la institución. Valida el límite max_users de forma atómica."""
    with license_guard(institution, "users"):
        existing = InstitutionMembership.objects.select_for_update().filter(institution=institution, user=user).first()
        if existing and existing.is_active:
            raise Conflict("El usuario ya es miembro de la institución.")
        if existing:
            existing.role, existing.is_active = role, True
            existing.save(update_fields=["role", "is_active", "updated_at"])
            return existing
        return InstitutionMembership.objects.create(institution=institution, user=user, role=role)


def create_user_with_membership(*, institution, email, password, first_name, last_name, phone="", role):
    with transaction.atomic():
        user = User.objects.filter(email=email.lower()).first()
        if user is None:
            user = User.objects.create_user(
                email=email, password=password, first_name=first_name, last_name=last_name, phone=phone
            )
        return add_member(institution=institution, user=user, role=role)


def update_membership(membership, *, role=None, is_active=None) -> InstitutionMembership:
    if _would_remove_last_admin(membership, new_role=role, new_active=is_active):
        raise LastAdmin()
    reactivating = is_active is True and not membership.is_active
    with transaction.atomic():
        if reactivating:
            LicenseValidationService.check_limit(membership.institution, "users")
        if role is not None:
            membership.role = role
        if is_active is not None:
            membership.is_active = is_active
        membership.save()
    return membership


