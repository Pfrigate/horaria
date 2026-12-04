import logging

from apps.audit import context
from apps.common.logging import scrub

logger = logging.getLogger("horaria.audit")

EXCLUDED_FIELDS = {"password", "updated_at", "license_key"}


def _jsonable(v):
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    if isinstance(v, (list, tuple)):
        return [_jsonable(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    return str(v)


def record(action, *, entity, entity_id="", user=None, institution=None, changes=None):
    from apps.audit.models import AuditLog

    ctx_user, ctx_inst, ip = context.current()
    user = user or ctx_user
    institution = institution or ctx_inst
    clean = scrub(_jsonable(changes or {}))
    try:
        AuditLog.objects.create(
            user=user if getattr(user, "pk", None) else None,
            institution=institution if getattr(institution, "pk", None) else None,
            action=action,
            entity=entity,
            entity_id=str(entity_id or ""),
            changes=clean,
            ip_address=ip,
        )
    except Exception:  # la auditoría nunca debe tumbar la operación de negocio
        logger.exception("audit.write_failed", extra={"action": action, "entity": entity})
