import uuid

from django.conf import settings
from django.db import models

from apps.common.roles import Role


class Institution(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField("nombre", max_length=200)
    code = models.SlugField("código", max_length=50, unique=True)
    legal_name = models.CharField("razón social", max_length=255, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    timezone = models.CharField(max_length=64, default="America/Mexico_City")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "institución"
        verbose_name_plural = "instituciones"

    def __str__(self):
        return self.name


class InstitutionMembership(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.ForeignKey(Institution, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=32, choices=Role.choices, default=Role.VIEWER)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["institution", "user"], name="uniq_membership")]
        ordering = ["institution", "user"]
        verbose_name = "membresía"

    def __str__(self):
        return f"{self.user} @ {self.institution} ({self.role})"
