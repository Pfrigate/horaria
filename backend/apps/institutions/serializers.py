from django.contrib.auth import password_validation
from rest_framework import serializers

from apps.accounts.models import User
from apps.common.roles import Role
from apps.institutions.models import Institution, InstitutionMembership


class InstitutionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Institution
        fields = ["id", "name", "code", "legal_name", "email", "phone", "address", "timezone", "is_active",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "is_active", "created_at", "updated_at"]


class MembershipSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", read_only=True)
    user_name = serializers.SerializerMethodField()
    email = serializers.EmailField(write_only=True, required=False, help_text="Email de un usuario existente")

    class Meta:
        model = InstitutionMembership
        fields = ["id", "institution", "user", "user_email", "user_name", "email", "role", "is_active",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "institution", "user", "created_at", "updated_at"]

    def get_user_name(self, obj) -> str:
        return obj.user.get_full_name()

    def validate(self, attrs):
        if self.instance is None:
            email = attrs.get("email")
            if not email:
                raise serializers.ValidationError({"email": "Obligatorio al crear una membresía."})
            user = User.objects.filter(email=email.lower(), is_active=True).first()
            if user is None:
                raise serializers.ValidationError({"email": "No existe un usuario activo con ese email."})
            attrs["user"] = user
        return attrs


class InstitutionUserSerializer(serializers.ModelSerializer):
    """Usuario visto desde una institución: incluye su rol en ella."""

    role = serializers.ChoiceField(choices=Role.choices, write_only=True, required=False, default=Role.VIEWER)
    password = serializers.CharField(write_only=True, required=False, style={"input_type": "password"})
    membership = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "phone", "is_active", "last_login", "created_at",
                  "role", "password", "membership"]
        read_only_fields = ["id", "is_active", "last_login", "created_at"]
        extra_kwargs = {"email": {"validators": []}}

    def get_membership(self, obj) -> dict | None:
        inst = self.context.get("institution")
        m = obj.memberships.filter(institution=inst).first() if inst else None
        return {"id": str(m.id), "role": m.role, "is_active": m.is_active} if m else None

    def validate(self, attrs):
        if self.instance is None:
            exists = User.objects.filter(email=attrs["email"].lower()).exists()
            if not exists:
                if not attrs.get("password"):
                    raise serializers.ValidationError({"password": "Obligatoria para usuarios nuevos."})
                password_validation.validate_password(attrs["password"])
        return attrs
