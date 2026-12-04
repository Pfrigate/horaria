from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import InstitutionRolePermission
from apps.common.views import TenantContextMixin
from apps.licensing.models import LicensePlan
from apps.licensing.serializers import InstitutionLicenseSerializer, LicensePlanSerializer
from apps.licensing.services import LicenseValidationService


class _TenantAPIView(TenantContextMixin, APIView):
    permission_classes = [permissions.IsAuthenticated, InstitutionRolePermission]


class CurrentLicenseView(_TenantAPIView):
    @extend_schema(responses=InstitutionLicenseSerializer)
    def get(self, request):
        lic = LicenseValidationService.get_license(request.institution)
        return Response(InstitutionLicenseSerializer(lic).data)


class LicenseUsageView(_TenantAPIView):
    @extend_schema(responses=dict)
    def get(self, request):
        return Response(LicenseValidationService.usage(request.institution))


class LicenseStatusView(_TenantAPIView):
    @extend_schema(responses=dict)
    def get(self, request):
        lic = LicenseValidationService.get_license(request.institution)
        days = None
        if lic.expires_at:
            days = max((lic.expires_at - timezone.now()).days, 0)
        usage = LicenseValidationService.usage(request.institution)
        return Response(
            {
                "status": lic.effective_status,
                "is_valid": lic.is_valid,
                "plan": lic.plan.code,
                "is_demo": lic.plan.is_demo,
                "expires_at": lic.expires_at,
                "days_remaining": days,
                "limits_reached": [k for k, v in usage.items() if v["reached"]],
                "features": {
                    "schedule_generation": lic.plan.allow_schedule_generation,
                    "exports": lic.plan.allow_exports,
                    "advanced_constraints": lic.plan.allow_advanced_constraints,
                },
            }
        )


class LicensePlanListView(generics.ListAPIView):
    serializer_class = LicensePlanSerializer
    queryset = LicensePlan.objects.filter(is_active=True)
    pagination_class = None
