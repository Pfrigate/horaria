from rest_framework import serializers

from apps.availability.models import TeacherAvailability
from apps.common.serializers import InstitutionScopedSerializer


class TeacherAvailabilitySerializer(InstitutionScopedSerializer):
    class Meta:
        model = TeacherAvailability
        fields = ["id", "institution", "teacher", "weekday", "start_time", "end_time", "availability_type",
                  "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "institution", "created_at", "updated_at"]

    def validate(self, attrs):
        start = attrs.get("start_time", getattr(self.instance, "start_time", None))
        end = attrs.get("end_time", getattr(self.instance, "end_time", None))
        if start and end and end <= start:
            raise serializers.ValidationError({"end_time": "Debe ser posterior a la hora de inicio."})
        return attrs
