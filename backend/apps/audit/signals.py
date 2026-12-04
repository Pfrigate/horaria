"""Auditoría automática de altas, cambios y bajas de los modelos relevantes."""

from django.apps import apps
from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_delete, post_save, pre_save

from apps.audit.services import EXCLUDED_FIELDS, record

AUDITED = [
    "accounts.User",
    "institutions.Institution",
    "institutions.InstitutionMembership",
    "academics.AcademicPeriod",
    "academics.AcademicGroup",
    "academics.Subject",
    "academics.Teacher",
    "academics.Classroom",
    "academics.TeachingAssignment",
    "academics.TimeSlot",
    "availability.TeacherAvailability",
    "licensing.LicensePlan",
    "licensing.InstitutionLicense",
    "scheduling.SchedulingConfiguration",
    "scheduling.Schedule",
]


def _snapshot(instance):
    return {
        f.attname: getattr(instance, f.attname, None)
        for f in instance._meta.concrete_fields
        if f.attname not in EXCLUDED_FIELDS and not f.primary_key
    }


def _institution_of(instance):
    from apps.institutions.models import Institution

    if isinstance(instance, Institution):
        return instance
    return getattr(instance, "institution", None) if getattr(instance, "institution_id", None) else None


def _on_pre_save(sender, instance, raw=False, **kwargs):
    """Estado previo leído de la base (post_init no sirve: _state.adding aún es True al cargar)."""
    if raw or instance._state.adding:
        instance._audit_snapshot = {}
        return
    previous = sender._default_manager.filter(pk=instance.pk).first()
    instance._audit_snapshot = _snapshot(previous) if previous is not None else {}


def _on_save(sender, instance, created, raw=False, **kwargs):
    if raw:
        return
    new = _snapshot(instance)
    old = getattr(instance, "_audit_snapshot", {}) or {}
    if created:
        changes = {k: [None, v] for k, v in new.items() if v not in (None, "")}
        action = "CREATE"
    else:
        changes = {k: [old.get(k), v] for k, v in new.items() if old.get(k) != v}
        if not changes:
            return
        action = "UPDATE"
        if "is_active" in changes:
            action = "ACTIVATE" if new["is_active"] else "DEACTIVATE"
        if set(changes) <= {"last_login"}:
            return  # el login se audita por separado
    record(action, entity=sender.__name__, entity_id=instance.pk, institution=_institution_of(instance),
           changes=changes)


def _on_delete(sender, instance, **kwargs):
    record("DELETE", entity=sender.__name__, entity_id=instance.pk, institution=_institution_of(instance),
           changes={"deleted": str(instance)})


def _on_login(sender, request, user, **kwargs):
    record("LOGIN", entity="User", entity_id=user.pk, user=user)


def _on_login_failed(sender, credentials, request=None, **kwargs):
    # Django ya sustituye la contraseña por asteriscos; solo se guarda el identificador.
    record("LOGIN_FAILED", entity="User", changes={"email": credentials.get("email") or credentials.get("username")})


def _on_logout(sender, request, user, **kwargs):
    if user is not None:
        record("LOGOUT", entity="User", entity_id=user.pk, user=user)


def connect_all():
    for label in AUDITED:
        model = apps.get_model(label)
        uid = f"audit-{label}"
        pre_save.connect(_on_pre_save, sender=model, dispatch_uid=uid + "-pre")
        post_save.connect(_on_save, sender=model, dispatch_uid=uid + "-save")
        post_delete.connect(_on_delete, sender=model, dispatch_uid=uid + "-delete")
    user_logged_in.connect(_on_login, dispatch_uid="audit-login")
    user_login_failed.connect(_on_login_failed, dispatch_uid="audit-login-failed")
    user_logged_out.connect(_on_logout, dispatch_uid="audit-logout")
