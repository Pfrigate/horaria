"""Contexto de la petición actual (usuario, institución, IP) para la auditoría."""

from contextvars import ContextVar

_request: ContextVar = ContextVar("audit_request", default=None)


def set_request(request):
    return _request.set(request)


def reset(token):
    _request.reset(token)


def current():
    """(user, institution, ip) de la petición en curso; (None, None, None) fuera de HTTP (Celery)."""
    req = _request.get()
    if req is None:
        return None, None, None
    user = getattr(req, "user", None)
    if user is not None and not getattr(user, "is_authenticated", False):
        user = None
    ip = req.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip() or req.META.get("REMOTE_ADDR")
    return user, getattr(req, "institution", None), ip or None
