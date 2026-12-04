from django.conf import settings
from rest_framework import serializers

from apps.common.serializers import InstitutionScopedSerializer
from apps.scheduling.models import Schedule, ScheduleGeneration, ScheduleSession, SchedulingConfiguration
from integrations.solver.exceptions import InvalidSolverOptions
from integrations.solver.options import normalize_hard_options, normalize_soft_options


class SchedulingConfigurationSerializer(InstitutionScopedSerializer):
    class Meta:
        model = SchedulingConfiguration
        fields = ["id", "institution", "academic_period", "name", "solver_timeout_seconds", "solver_threads",
                  "random_seed", "hard_constraints_options", "soft_constraints_options", "is_active",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "institution", "created_at", "updated_at"]

    def validate_solver_timeout_seconds(self, v):
        mx = settings.HORARIA["MAX_SOLVER_TIMEOUT_SECONDS"]
        if v > mx:
            raise serializers.ValidationError(f"Máximo {mx} segundos.")
        return v

    def validate_solver_threads(self, v):
        mx = settings.HORARIA["MAX_SOLVER_THREADS"]
        if v > mx:
            raise serializers.ValidationError(f"Máximo {mx} hilos.")
        return v

    def validate_hard_constraints_options(self, v):
        try:
            return normalize_hard_options(v)
        except InvalidSolverOptions as exc:
            raise serializers.ValidationError(str(exc))

    def validate(self, attrs):
        if self.instance is None:  # los valores por defecto también se normalizan
            attrs.setdefault("hard_constraints_options", normalize_hard_options({}))
            attrs.setdefault("soft_constraints_options", {})
        return attrs

    def validate_soft_constraints_options(self, v):
        try:
            return normalize_soft_options(v)
        except InvalidSolverOptions as exc:
            raise serializers.ValidationError(str(exc))


class ScheduleGenerationSerializer(serializers.ModelSerializer):
    schedule_id = serializers.SerializerMethodField()

    class Meta:
        model = ScheduleGeneration
        fields = ["id", "institution", "academic_period", "configuration", "requested_by", "status", "started_at",
                  "finished_at", "execution_time_ms", "solver_status", "score", "conflict_count", "error_message",
                  "solver_metadata", "schedule_id", "created_at", "updated_at"]
        read_only_fields = fields

    def get_schedule_id(self, obj) -> str | None:
        sched = Schedule.objects.filter(generation=obj).only("pk").first()
        return str(sched.pk) if sched else None


class GenerationRequestSerializer(serializers.Serializer):
    configuration = serializers.PrimaryKeyRelatedField(queryset=SchedulingConfiguration.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        inst = self.context.get("institution")
        if inst is not None:
            self.fields["configuration"].queryset = SchedulingConfiguration.objects.filter(
                institution=inst, is_active=True
            )


class ScheduleSerializer(serializers.ModelSerializer):
    session_count = serializers.IntegerField(read_only=True)
    solver_status = serializers.CharField(source="generation.solver_status", read_only=True)

    class Meta:
        model = Schedule
        fields = ["id", "institution", "academic_period", "generation", "name", "version", "status", "score",
                  "solver_status", "session_count", "created_by", "created_at", "published_at"]
        read_only_fields = fields


class ScheduleDetailSerializer(ScheduleSerializer):
    class Meta(ScheduleSerializer.Meta):
        fields = ScheduleSerializer.Meta.fields + ["schedule_data"]
        read_only_fields = fields


class ScheduleSessionSerializer(serializers.ModelSerializer):
    teacher_name = serializers.CharField(source="teacher.full_name", read_only=True)
    subject_name = serializers.CharField(source="subject.name", read_only=True)
    group_code = serializers.CharField(source="academic_group.code", read_only=True)
    classroom_code = serializers.CharField(source="classroom.__str__", read_only=True)

    class Meta:
        model = ScheduleSession
        fields = ["id", "teaching_assignment", "teacher", "teacher_name", "subject", "subject_name",
                  "academic_group", "group_code", "classroom", "classroom_code", "weekday", "start_time",
                  "end_time", "duration", "shift", "solver_timeslot_id"]
        read_only_fields = fields
