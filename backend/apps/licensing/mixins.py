from django.db import transaction

from apps.licensing.services import LicenseValidationService, license_guard


class LicensedResourceMixin:
    """Para viewsets tenant: valida el límite `license_resource` en altas y reactivaciones."""

    license_resource: str | None = None

    def perform_create(self, serializer):
        if not self.license_resource or not serializer.validated_data.get("is_active", True):
            return super().perform_create(serializer)
        with license_guard(self.request.institution, self.license_resource):
            super().perform_create(serializer)

    def perform_update(self, serializer):
        reactivating = (
            self.license_resource
            and serializer.validated_data.get("is_active") is True
            and not serializer.instance.is_active
        )
        if not reactivating:
            return super().perform_update(serializer)
        with transaction.atomic():
            LicenseValidationService.check_limit(self.request.institution, self.license_resource)
            super().perform_update(serializer)
