from apps.availability.models import TeacherAvailability
from apps.availability.serializers import TeacherAvailabilitySerializer
from apps.common.views import TenantScopedViewSet


class TeacherAvailabilityViewSet(TenantScopedViewSet):
    queryset = TeacherAvailability.objects.select_related("teacher")
    serializer_class = TeacherAvailabilitySerializer
    filterset_fields = ["teacher", "weekday", "availability_type", "is_active"]
    ordering_fields = ["weekday", "start_time"]
    soft_delete = False  # la disponibilidad no tiene histórico propio: se elimina
