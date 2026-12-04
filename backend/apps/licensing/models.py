import secrets
import uuid

from django.db import models
from django.utils import timezone


class LicensePlan(models.Model):
    """Límites vacíos (NULL) significan ilimitado. Editable desde Django Admin."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100)
    code = models.SlugField(max_length=50, unique=True)
    description = models.TextField(blank=True)
    max_teachers = models.PositiveIntegerField(null=True, blank=True)
    max_institutions = models.PositiveIntegerField(
        null=True, blank=True, help_text="Instituciones que un mismo administrador puede crear/poseer."
    )
    max_users = models.PositiveIntegerField(null=True, blank=True)
    max_academic_periods = models.PositiveIntegerField(null=True, blank=True)
    max_schedules = models.PositiveIntegerField(
        null=True, blank=True, help_text="Horarios no archivados + generaciones en curso."
    )
    allow_exports = models.BooleanField(default=False)
    allow_advanced_constraints = models.BooleanField(default=False)
    allow_schedule_generation = models.BooleanField(default=True)
    duration_days = models.PositiveIntegerField(null=True, blank=True, help_text="Vacío = sin vencimiento.")
    is_demo = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "plan de licencia"
        verbose_name_plural = "planes de licencia"

    def __str__(self):
        return f"{self.name} ({self.code})"


def generate_license_key() -> str:
    raw = secrets.token_hex(8).upper()
    return "HOR-" + "-".join(raw[i : i + 4] for i in range(0, 16, 4))


class LicenseStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Activa"
    EXPIRED = "EXPIRED", "Expirada"
    SUSPENDED = "SUSPENDED", "Suspendida"
    REVOKED = "REVOKED", "Revocada"


class InstitutionLicense(models.Model):
    """Licencia vigente de una institución (una por institución; el cambio de plan la actualiza
    y queda registrado en auditoría, sin tocar datos académicos ni históricos)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.OneToOneField(
        "institutions.Institution", on_delete=models.CASCADE, related_name="license"
    )
    plan = models.ForeignKey(LicensePlan, on_delete=models.PROTECT, related_name="licenses")
    license_key = models.CharField(max_length=32, unique=True, default=generate_license_key, editable=False)
    status = models.CharField(max_length=16, choices=LicenseStatus.choices, default=LicenseStatus.ACTIVE)
    starts_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    max_teachers_override = models.PositiveIntegerField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "licencia institucional"
        verbose_name_plural = "licencias institucionales"

    def __str__(self):
        return f"{self.institution} · {self.plan.code} · {self.status}"

    @property
    def effective_status(self) -> str:
        """El vencimiento se evalúa al vuelo aunque el job de expiración aún no haya corrido."""
        now = timezone.now()
        if self.status == LicenseStatus.ACTIVE:
            if self.expires_at and self.expires_at <= now:
                return LicenseStatus.EXPIRED
            if self.starts_at and self.starts_at > now:
                return LicenseStatus.SUSPENDED
        return self.status

    @property
    def is_valid(self) -> bool:
        return self.effective_status == LicenseStatus.ACTIVE
