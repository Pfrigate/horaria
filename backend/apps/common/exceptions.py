"""Errores de dominio con cuerpo JSON plano {code, message, ...}."""

from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.views import exception_handler


class DomainError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "DOMAIN_ERROR"
    default_message = "Error de dominio."

    def __init__(self, message: str | None = None, **extra):
        self.message = message or self.default_message
        self.extra = extra
        super().__init__(detail=self.message, code=self.code)

    @property
    def payload(self) -> dict:
        return {"code": self.code, "message": self.message, **self.extra}


class InstitutionRequired(DomainError):
    status_code = status.HTTP_400_BAD_REQUEST
    code = "INSTITUTION_REQUIRED"
    default_message = "Indique la institución con la cabecera X-Institution-ID."


class InstitutionAccessDenied(DomainError):
    status_code = status.HTTP_403_FORBIDDEN
    code = "INSTITUTION_ACCESS_DENIED"
    default_message = "No tiene una membresía activa en la institución indicada."


class Conflict(DomainError):
    status_code = status.HTTP_409_CONFLICT
    code = "CONFLICT"


def api_exception_handler(exc, context):
    if isinstance(exc, DomainError):
        response = exception_handler(exc, context)
        if response is not None:
            response.data = exc.payload
        return response
    return exception_handler(exc, context)
