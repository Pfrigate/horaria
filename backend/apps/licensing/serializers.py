from rest_framework import serializers

from apps.licensing.models import InstitutionLicense, LicensePlan


class LicensePlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = LicensePlan
        fields = ["id", "name", "code", "description", "max_teachers", "max_institutions", "max_users",
                  "max_academic_periods", "max_schedules", "allow_exports", "allow_advanced_constraints",
                  "allow_schedule_generation", "duration_days", "is_demo"]


class InstitutionLicenseSerializer(serializers.ModelSerializer):
    plan = LicensePlanSerializer(read_only=True)
    effective_status = serializers.CharField(read_only=True)
    is_valid = serializers.BooleanField(read_only=True)

    class Meta:
        model = InstitutionLicense
        fields = ["id", "institution", "plan", "license_key", "status", "effective_status", "is_valid",
                  "starts_at", "expires_at", "max_teachers_override", "created_at", "updated_at"]
