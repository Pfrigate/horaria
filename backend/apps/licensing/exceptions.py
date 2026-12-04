from rest_framework import status

from apps.common.exceptions import DomainError


class LicenseError(DomainError):
    status_code = status.HTTP_403_FORBIDDEN


class LicenseLimitReached(LicenseError):
    code = "LICENSE_LIMIT_REACHED"


class LicenseFeatureDenied(LicenseError):
    code = "LICENSE_FEATURE_NOT_ALLOWED"


class LicenseInactive(LicenseError):
    code = "LICENSE_INACTIVE"


class NoLicense(LicenseError):
    code = "LICENSE_NOT_FOUND"
    default_message = "La institución no tiene licencia asignada."


class LicenseConfigurationError(DomainError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "LICENSE_CONFIGURATION_ERROR"
