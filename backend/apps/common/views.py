from django.db import connection
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import InstitutionRolePermission
from apps.common.tenancy import resolve_institution


class TenantContextMixin:
    """Resuelve request.institution y request.membership_role tras autenticar y antes de los permisos."""

    def check_permissions(self, request):
        if request.user and request.user.is_authenticated:
            institution, role = resolve_institution(request)
            request.institution = institution
            request.membership_role = role
            request._request.institution = institution  # visible para la auditoría
        super().check_permissions(request)


class TenantScopedViewSet(TenantContextMixin, viewsets.ModelViewSet):
    """CRUD aislado por institución: el queryset siempre se filtra por request.institution."""

    permission_classes = [permissions.IsAuthenticated, InstitutionRolePermission]
    # Las bajas son lógicas por defecto: DELETE desactiva (is_active=False) si el modelo lo admite.
    soft_delete = True

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return super().get_queryset().none()
        return super().get_queryset().filter(institution=self.request.institution)

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["institution"] = getattr(self.request, "institution", None)
        return ctx

    def perform_create(self, serializer):
        serializer.save(institution=self.request.institution)

    def perform_destroy(self, instance):
        if self.soft_delete and hasattr(instance, "is_active"):
            instance.is_active = False
            instance.save(update_fields=["is_active", "updated_at"])
        else:
            instance.delete()


class HealthView(APIView):
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_classes = []

    @extend_schema(responses={200: dict})
    def get(self, request):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        return Response({"status": "ok"})
