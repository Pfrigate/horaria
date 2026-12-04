from rest_framework import permissions, serializers, viewsets

from apps.audit.models import AuditLog
from apps.common.permissions import InstitutionRolePermission
from apps.common.roles import Role
from apps.common.views import TenantContextMixin


class AuditLogSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", read_only=True, default=None)

    class Meta:
        model = AuditLog
        fields = ["id", "user", "user_email", "institution", "action", "entity", "entity_id", "changes",
                  "ip_address", "created_at"]


class AuditLogViewSet(TenantContextMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditLogSerializer
    permission_classes = [permissions.IsAuthenticated, InstitutionRolePermission]
    read_role = Role.INSTITUTION_ADMIN
    filterset_fields = ["action", "entity", "entity_id", "user"]
    ordering_fields = ["created_at"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return AuditLog.objects.none()
        return AuditLog.objects.filter(institution=self.request.institution).select_related("user")
