from django.db import transaction
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.accounts.models import User
from apps.common.permissions import InstitutionRolePermission
from apps.common.roles import Role, role_at_least
from apps.common.views import TenantContextMixin
from apps.institutions import services
from apps.institutions.models import Institution, InstitutionMembership
from apps.institutions.serializers import InstitutionSerializer, InstitutionUserSerializer, MembershipSerializer


class InstitutionViewSet(viewsets.ModelViewSet):
    """Instituciones visibles para el usuario. No usa X-Institution-ID: es el catálogo de tenants."""

    serializer_class = InstitutionSerializer
    search_fields = ["name", "code"]
    filterset_fields = ["is_active"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Institution.objects.none()
        user = self.request.user
        qs = Institution.objects.all()
        if user.is_superadmin:
            return qs
        return qs.filter(memberships__user=user, memberships__is_active=True, is_active=True).distinct()

    def _role_in(self, institution):
        if self.request.user.is_superadmin:
            return "SUPERADMIN"
        m = InstitutionMembership.objects.filter(
            user=self.request.user, institution=institution, is_active=True
        ).first()
        return m.role if m else None

    def perform_create(self, serializer):
        inst = services.create_institution(owner=self.request.user, data=dict(serializer.validated_data))
        serializer.instance = inst

    def perform_update(self, serializer):
        if not role_at_least(self._role_in(serializer.instance), Role.INSTITUTION_ADMIN):
            raise PermissionDenied("Se requiere INSTITUTION_ADMIN.")
        serializer.save()

    def perform_destroy(self, instance):
        if not self.request.user.is_superadmin:
            raise PermissionDenied("Solo SUPERADMIN puede desactivar instituciones.")
        instance.is_active = False
        instance.save(update_fields=["is_active", "updated_at"])


class MembershipViewSet(TenantContextMixin, viewsets.ModelViewSet):
    serializer_class = MembershipSerializer
    permission_classes = [permissions.IsAuthenticated, InstitutionRolePermission]
    read_role = Role.INSTITUTION_ADMIN
    write_role = Role.INSTITUTION_ADMIN
    filterset_fields = ["role", "is_active"]
    search_fields = ["user__email", "user__first_name", "user__last_name"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return InstitutionMembership.objects.none()
        return InstitutionMembership.objects.select_related("user").filter(institution=self.request.institution)

    def perform_create(self, serializer):
        data = serializer.validated_data
        serializer.instance = services.add_member(
            institution=self.request.institution, user=data["user"], role=data.get("role", Role.VIEWER)
        )

    def perform_update(self, serializer):
        data = serializer.validated_data
        serializer.instance = services.update_membership(
            serializer.instance, role=data.get("role"), is_active=data.get("is_active")
        )

    def perform_destroy(self, instance):
        services.update_membership(instance, is_active=False)


class InstitutionUserViewSet(TenantContextMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                             mixins.CreateModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Usuarios de la institución activa. Alta = usuario (o existente) + membresía.

    Las modificaciones de rol/estado se hacen en /memberships/; DELETE desactiva la membresía,
    nunca la cuenta global (un usuario puede pertenecer a otras instituciones).
    """

    serializer_class = InstitutionUserSerializer
    permission_classes = [permissions.IsAuthenticated, InstitutionRolePermission]
    read_role = Role.INSTITUTION_ADMIN
    write_role = Role.INSTITUTION_ADMIN
    search_fields = ["email", "first_name", "last_name"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return User.objects.none()
        return User.objects.filter(memberships__institution=self.request.institution).distinct()

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        ctx["institution"] = getattr(self.request, "institution", None)
        return ctx

    def create(self, request, *args, **kwargs):
        ser = self.get_serializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        membership = services.create_user_with_membership(
            institution=request.institution,
            email=d["email"],
            password=d.get("password"),
            first_name=d.get("first_name", ""),
            last_name=d.get("last_name", ""),
            phone=d.get("phone", ""),
            role=d.get("role", Role.VIEWER),
        )
        out = self.get_serializer(membership.user)
        return Response(out.data, status=status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        membership = InstitutionMembership.objects.get(institution=self.request.institution, user=instance)
        with transaction.atomic():
            services.update_membership(membership, is_active=False)
