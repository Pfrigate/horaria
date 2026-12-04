"""Servicio central de validación de licencias.

Atomicidad: `check_limit` bloquea la fila de InstitutionLicense (SELECT ... FOR UPDATE) dentro
de la transacción del llamador. Dos altas simultáneas de la misma institución se serializan en
ese bloqueo, de modo que la segunda cuenta ya el registro creado por la primera. Por eso las
altas deben ejecutarse dentro de `license_guard(...)`, que abre la transacción y la mantiene
hasta que el registro protegido se ha insertado.
"""

from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.licensing.exceptions import (
    LicenseConfigurationError,
    LicenseFeatureDenied,
    LicenseInactive,
    LicenseLimitReached,
    NoLicense,
)
from apps.licensing.models import InstitutionLicense, LicensePlan, LicenseStatus
from apps.licensing.registry import FEATURES, all_resources, get_resource

_STATUS_MSG = {
    LicenseStatus.EXPIRED: "La licencia de la institución ha expirado.",
    LicenseStatus.SUSPENDED: "La licencia de la institución está suspendida.",
    LicenseStatus.REVOKED: "La licencia de la institución fue revocada.",
}


class LicenseValidationService:
    @staticmethod
    def get_license(institution, *, lock=False) -> InstitutionLicense:
        qs = InstitutionLicense.objects.select_related("plan")
        if lock:
            qs = qs.select_for_update(of=("self",))
        lic = qs.filter(institution=institution).first()
        if lic is None:
            raise NoLicense()
        return lic

    @staticmethod
    def ensure_active(lic: InstitutionLicense):
        status = lic.effective_status
        if status != LicenseStatus.ACTIVE:
            raise LicenseInactive(_STATUS_MSG.get(status, "Licencia no vigente."), status=status)

    @staticmethod
    def effective_limit(lic: InstitutionLicense, resource: str) -> int | None:
        res = get_resource(resource)
        if res.override_field:
            override = getattr(lic, res.override_field)
            if override is not None:
                return override
        return getattr(lic.plan, res.plan_field)

    @classmethod
    def check_limit(cls, institution, resource: str, *, adding: int = 1) -> InstitutionLicense:
        """Debe llamarse dentro de una transacción (ver license_guard)."""
        if not transaction.get_connection().in_atomic_block:
            raise RuntimeError("check_limit requiere una transacción activa: use license_guard().")
        lic = cls.get_license(institution, lock=True)
        cls.ensure_active(lic)
        limit = cls.effective_limit(lic, resource)
        if limit is None:
            return lic
        res = get_resource(resource)
        current = res.counter(institution)
        if current + adding > limit:
            raise LicenseLimitReached(
                f"Se alcanzó el límite de {res.label} permitido por la licencia.",
                limit=limit,
                current=current,
                resource=resource,
            )
        return lic

    @classmethod
    def check_feature(cls, institution, feature: str) -> InstitutionLicense:
        lic = cls.get_license(institution)
        cls.ensure_active(lic)
        field, label = FEATURES[feature]
        if not getattr(lic.plan, field):
            raise LicenseFeatureDenied(
                f"El plan de la licencia no incluye {label}.", feature=feature, plan=lic.plan.code
            )
        return lic

    @classmethod
    def check_owner_institutions(cls, user):
        """max_institutions: instituciones donde el usuario es INSTITUTION_ADMIN activo.

        Se toma el mayor límite entre las licencias de esas instituciones (o el plan DEMO si no
        administra ninguna)."""
        from apps.common.roles import Role
        from apps.institutions.models import InstitutionMembership

        owned = list(
            InstitutionMembership.objects.select_for_update()
            .filter(user=user, role=Role.INSTITUTION_ADMIN, is_active=True, institution__is_active=True)
            .values_list("institution_id", flat=True)
        )
        if owned:
            limits = list(
                InstitutionLicense.objects.filter(institution_id__in=owned).values_list(
                    "plan__max_institutions", flat=True
                )
            )
            limit = None if any(v is None for v in limits) else max(limits, default=0)
        else:
            limit = get_demo_plan().max_institutions
        if limit is not None and len(owned) + 1 > limit:
            raise LicenseLimitReached(
                "Se alcanzó el límite de instituciones permitido por la licencia.",
                limit=limit,
                current=len(owned),
                resource="institutions",
            )

    @classmethod
    def usage(cls, institution) -> dict:
        lic = cls.get_license(institution)
        out = {}
        for name, res in all_resources().items():
            current = res.counter(institution)
            limit = cls.effective_limit(lic, name)
            out[name] = {
                "label": res.label,
                "current": current,
                "limit": limit,
                "remaining": None if limit is None else max(limit - current, 0),
                "reached": limit is not None and current >= limit,
            }
        return out


@contextmanager
def license_guard(institution, resource: str, *, adding: int = 1):
    """`with license_guard(inst, "teachers"): Teacher.objects.create(...)` — validación atómica."""
    with transaction.atomic():
        LicenseValidationService.check_limit(institution, resource, adding=adding)
        yield


def get_demo_plan() -> LicensePlan:
    code = settings.HORARIA["DEMO_PLAN_CODE"]
    plan = LicensePlan.objects.filter(code=code, is_active=True).first()
    if plan is None:
        raise LicenseConfigurationError(
            f"No existe el plan '{code}' activo. Ejecute: python manage.py seed_license_plans"
        )
    return plan


def assign_demo_license(institution) -> InstitutionLicense:
    plan = get_demo_plan()
    now = timezone.now()
    expires = now + timedelta(days=plan.duration_days) if plan.duration_days else None
    return InstitutionLicense.objects.create(institution=institution, plan=plan, starts_at=now, expires_at=expires)


def change_plan(lic: InstitutionLicense, new_plan: LicensePlan, *, by=None, reset_period=True) -> InstitutionLicense:
    """Cambia de plan conservando todos los datos. Los registros que excedan el nuevo límite no se
    borran ni se ocultan: solo se impiden nuevas altas hasta volver a estar dentro del límite."""
    from apps.audit.services import record

    with transaction.atomic():
        lic = InstitutionLicense.objects.select_for_update().get(pk=lic.pk)
        old = lic.plan
        lic.plan = new_plan
        if reset_period:
            now = timezone.now()
            lic.starts_at = now
            lic.expires_at = now + timedelta(days=new_plan.duration_days) if new_plan.duration_days else None
        if lic.status == LicenseStatus.EXPIRED:
            lic.status = LicenseStatus.ACTIVE
        lic.save()
        record(
            "LICENSE_PLAN_CHANGED",
            entity="InstitutionLicense",
            entity_id=lic.pk,
            user=by,
            institution=lic.institution,
            changes={"plan": [old.code, new_plan.code]},
        )
    return lic


def expire_licenses() -> int:
    """Marca EXPIRED las licencias ACTIVE vencidas (para cron/beat). Las lecturas nunca se bloquean."""
    now = timezone.now()
    return InstitutionLicense.objects.filter(status=LicenseStatus.ACTIVE, expires_at__lte=now).update(
        status=LicenseStatus.EXPIRED, updated_at=now
    )
