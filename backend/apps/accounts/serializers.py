from django.contrib.auth import password_validation
from django.contrib.auth.signals import user_logged_in
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from apps.accounts.models import User
from apps.institutions.models import Institution, InstitutionMembership


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name", "phone", "is_active", "is_superadmin",
                  "created_at", "last_login"]
        read_only_fields = ["id", "email", "is_active", "is_superadmin", "created_at", "last_login"]


class MembershipBriefSerializer(serializers.ModelSerializer):
    institution_name = serializers.CharField(source="institution.name", read_only=True)

    class Meta:
        model = InstitutionMembership
        fields = ["id", "institution", "institution_name", "role", "is_active"]


class MeSerializer(UserSerializer):
    memberships = serializers.SerializerMethodField()

    class Meta(UserSerializer.Meta):
        fields = UserSerializer.Meta.fields + ["memberships"]

    @extend_schema_field(MembershipBriefSerializer(many=True))
    def get_memberships(self, obj):
        qs = obj.memberships.filter(is_active=True, institution__is_active=True).select_related("institution")
        return MembershipBriefSerializer(qs, many=True).data


class RegisterInstitutionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Institution
        fields = ["name", "code", "legal_name", "email", "phone", "address", "timezone"]
        extra_kwargs = {f: {"required": False} for f in ["legal_name", "email", "phone", "address", "timezone"]}


class RegisterSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=30, required=False, allow_blank=True)
    institution = RegisterInstitutionSerializer()

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("Ya existe una cuenta con este email.")
        return value

    def validate(self, attrs):
        user = User(email=attrs["email"], first_name=attrs["first_name"], last_name=attrs["last_name"])
        password_validation.validate_password(attrs["password"], user)
        return attrs


class LoginSerializer(TokenObtainPairSerializer):
    """Emite el par JWT y registra el inicio de sesión (y los fallos) en auditoría."""

    def validate(self, attrs):
        # Los fallos los notifica authenticate() con la señal user_login_failed (credenciales saneadas).
        request = self.context.get("request")
        data = super().validate(attrs)
        user_logged_in.send(sender=User, request=request, user=self.user)
        return data


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)

    def validate_current_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("La contraseña actual no es correcta.")
        return value

    def validate_new_password(self, value):
        password_validation.validate_password(value, self.context["request"].user)
        return value
