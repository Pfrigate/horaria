from django.db.models import ProtectedError
from rest_framework.exceptions import ValidationError

from apps.academics import serializers as s
from apps.academics.models import (
    AcademicGroup,
    AcademicPeriod,
    Classroom,
    Subject,
    Teacher,
    TeachingAssignment,
    TimeSlot,
)
from apps.common.views import TenantScopedViewSet
from apps.licensing.mixins import LicensedResourceMixin


class _Base(TenantScopedViewSet):
    def perform_destroy(self, instance):
        try:
            super().perform_destroy(instance)
        except ProtectedError as exc:
            raise ValidationError("No se puede eliminar: está referenciado por otros registros.") from exc


class AcademicPeriodViewSet(LicensedResourceMixin, _Base):
    queryset = AcademicPeriod.objects.all()
    serializer_class = s.AcademicPeriodSerializer
    license_resource = "academic_periods"
    filterset_fields = ["is_active", "code"]
    search_fields = ["name", "code"]
    ordering_fields = ["start_date", "name"]


class AcademicGroupViewSet(_Base):
    queryset = AcademicGroup.objects.select_related("academic_period")
    serializer_class = s.AcademicGroupSerializer
    filterset_fields = ["academic_period", "shift", "educational_program", "is_active"]
    search_fields = ["name", "code"]
    ordering_fields = ["code", "name"]


class SubjectViewSet(_Base):
    queryset = Subject.objects.all()
    serializer_class = s.SubjectSerializer
    filterset_fields = ["is_active", "session_duration"]
    search_fields = ["name", "code"]
    ordering_fields = ["name", "code"]


class TeacherViewSet(LicensedResourceMixin, _Base):
    queryset = Teacher.objects.all()
    serializer_class = s.TeacherSerializer
    license_resource = "teachers"
    filterset_fields = ["is_active"]
    search_fields = ["first_name", "last_name", "employee_number", "email"]
    ordering_fields = ["last_name", "employee_number"]


class ClassroomViewSet(_Base):
    queryset = Classroom.objects.all()
    serializer_class = s.ClassroomSerializer
    filterset_fields = ["is_active", "building", "classroom_type"]
    search_fields = ["name", "code", "building"]
    ordering_fields = ["building", "code", "capacity"]


class TeachingAssignmentViewSet(_Base):
    queryset = TeachingAssignment.objects.select_related("teacher", "subject", "academic_group", "classroom")
    serializer_class = s.TeachingAssignmentSerializer
    filterset_fields = ["academic_period", "teacher", "subject", "academic_group", "classroom", "is_active"]
    ordering_fields = ["academic_group__code", "subject__name"]


class TimeSlotViewSet(_Base):
    queryset = TimeSlot.objects.all()
    serializer_class = s.TimeSlotSerializer
    filterset_fields = ["weekday", "is_active"]
    ordering_fields = ["weekday", "start_time"]
