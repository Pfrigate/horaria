"""Resolución de la institución activa a partir de la cabecera X-Institution-ID.

Nunca se confía en filtros enviados por el cliente: la institución se valida contra
las membresías activas del usuario autenticado y todos los querysets se filtran por ella.
"""

import uuid

from apps.common.exceptions import InstitutionAccessDenied, InstitutionRequired
from apps.common.roles import SUPERADMIN

HEADER = "HTTP_X_INSTITUTION_ID"


def resolve_institution(request):
    """Devuelve (institution, role). Lanza InstitutionRequired/InstitutionAccessDenied."""
    from apps.institutions.models import Institution, InstitutionMembership

    user = request.user
    raw = request.META.get(HEADER)
    if raw:
        try:
            institution_id = uuid.UUID(str(raw))
        except ValueError:
            raise InstitutionAccessDenied("X-Institution-ID no es un UUID válido.")
        if getattr(user, "is_superadmin", False):
            institution = Institution.objects.filter(pk=institution_id).first()
            if institution is None:
                raise InstitutionAccessDenied()
            return institution, SUPERADMIN
        membership = (
            InstitutionMembership.objects.select_related("institution")
            .filter(user=user, institution_id=institution_id, is_active=True, institution__is_active=True)
            .first()
        )
        if membership is None:
            raise InstitutionAccessDenied()
        return membership.institution, membership.role

    if getattr(user, "is_superadmin", False):
        raise InstitutionRequired()
    memberships = list(
        InstitutionMembership.objects.select_related("institution").filter(
            user=user, is_active=True, institution__is_active=True
        )[:2]
    )
    if len(memberships) == 1:
        return memberships[0].institution, memberships[0].role
    if not memberships:
        raise InstitutionAccessDenied("El usuario no pertenece a ninguna institución activa.")
    raise InstitutionRequired("El usuario pertenece a varias instituciones: indique X-Institution-ID.")
