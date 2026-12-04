from rest_framework import serializers

from apps.academics.models import (
    AcademicGroup,
    AcademicPeriod,
    Classroom,
    Subject,
    Teacher,
    TeachingAssignment,
    TimeSlot,
)
from apps.common.serializers import InstitutionScopedSerializer

COMMON_RO = ["id", "institution", "created_at", "updated_at"]


class AcademicPeriodSerializer(InstitutionScopedSerializer):
    class Meta:
        model = AcademicPeriod
        fields = COMMON_RO + ["name", "code", "start_date", "end_date", "is_active"]
        read_only_fields = COMMON_RO

    def validate(self, attrs):
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": "Debe ser posterior a la fecha de inicio."})
        return attrs


class AcademicGroupSerializer(InstitutionScopedSerializer):
    class Meta:
        model = AcademicGroup
        fields = COMMON_RO + ["academic_period", "name", "code", "grade_or_semester", "student_count", "shift",
                              "educational_program", "is_active"]
        read_only_fields = COMMON_RO


class SubjectSerializer(InstitutionScopedSerializer):
    class Meta:
        model = Subject
        fields = COMMON_RO + ["name", "code", "description", "hours_per_week", "session_duration",
                              "sessions_per_week", "is_active"]
        read_only_fields = COMMON_RO


class TeacherSerializer(InstitutionScopedSerializer):
    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = Teacher
        fields = COMMON_RO + ["employee_number", "first_name", "last_name", "full_name", "email", "phone",
                              "max_hours_per_day", "max_hours_per_week", "is_active"]
        read_only_fields = COMMON_RO


class ClassroomSerializer(InstitutionScopedSerializer):
    class Meta:
        model = Classroom
        fields = COMMON_RO + ["name", "building", "code", "capacity", "classroom_type", "is_active"]
        read_only_fields = COMMON_RO


class TeachingAssignmentSerializer(InstitutionScopedSerializer):
    required_hours = serializers.IntegerField(min_value=1, required=False)

    class Meta:
        model = TeachingAssignment
        fields = COMMON_RO + ["academic_period", "teacher", "subject", "academic_group", "classroom",
                              "required_hours", "is_active"]
        read_only_fields = COMMON_RO
        validators = []  # la unicidad se valida abajo con mensaje claro

    def validate(self, attrs):
        get = lambda f: attrs.get(f, getattr(self.instance, f, None))  # noqa: E731
        period, group, subject = get("academic_period"), get("academic_group"), get("subject")
        if group is not None and period is not None and group.academic_period_id != period.pk:
            raise serializers.ValidationError({"academic_group": "El grupo no pertenece al periodo indicado."})
        if "required_hours" not in attrs and self.instance is None and subject is not None:
            attrs["required_hours"] = subject.hours_per_week
        dup = TeachingAssignment.objects.filter(
            academic_period=period, teacher=get("teacher"), subject=subject, academic_group=group
        )
        if self.instance is not None:
            dup = dup.exclude(pk=self.instance.pk)
        if dup.exists():
            raise serializers.ValidationError("Ya existe esta asignación docente-materia-grupo en el periodo.")
        return attrs


class TimeSlotSerializer(InstitutionScopedSerializer):
    class Meta:
        model = TimeSlot
        fields = COMMON_RO + ["weekday", "start_time", "end_time", "is_active"]
        read_only_fields = COMMON_RO

    def validate(self, attrs):
        start = attrs.get("start_time", getattr(self.instance, "start_time", None))
        end = attrs.get("end_time", getattr(self.instance, "end_time", None))
        if start and end and end <= start:
            raise serializers.ValidationError({"end_time": "Debe ser posterior a la hora de inicio."})
        return attrs
