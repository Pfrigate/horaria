from django.contrib.auth.signals import user_logged_out
from django.db import transaction
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.audit.services import record
from apps.common.exceptions import DomainError


class InvalidToken(DomainError):
    code = "INVALID_TOKEN"
    default_message = "El token de renovación no es válido o ya fue revocado."


def register_account(*, email, password, first_name, last_name, phone="", institution: dict, request=None):
    """Crea usuario + institución + membresía INSTITUTION_ADMIN + licencia DEMO, todo o nada."""
    from apps.institutions.services import create_institution

    with transaction.atomic():
        user = User.objects.create_user(
            email=email, password=password, first_name=first_name, last_name=last_name, phone=phone or ""
        )
        inst = create_institution(owner=user, data=institution, enforce_owner_limit=False)
    return user, inst


def logout(*, user, refresh: str):
    try:
        token = RefreshToken(refresh)
    except TokenError as exc:
        raise InvalidToken() from exc
    if str(token.get("user_id")) != str(user.pk):
        raise InvalidToken()
    token.blacklist()
    user_logged_out.send(sender=User, request=None, user=user)


def change_password(*, user, new_password: str):
    """Cambia la contraseña y revoca todos los refresh tokens emitidos."""
    from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

    with transaction.atomic():
        user.set_password(new_password)
        user.save(update_fields=["password"])
        for tok in OutstandingToken.objects.filter(user=user).exclude(blacklistedtoken__isnull=False):
            BlacklistedToken.objects.get_or_create(token=tok)
        record("PASSWORD_CHANGE", entity="User", entity_id=user.pk, user=user)
