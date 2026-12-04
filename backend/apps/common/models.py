import uuid

from django.db import models


class TimeStampedModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class InstitutionScopedModel(TimeStampedModel):
    """Todo dato académico pertenece a una institución."""

    institution = models.ForeignKey("institutions.Institution", on_delete=models.CASCADE, related_name="+")

    class Meta:
        abstract = True


class Weekday(models.TextChoices):
    MONDAY = "MONDAY", "Lunes"
    TUESDAY = "TUESDAY", "Martes"
    WEDNESDAY = "WEDNESDAY", "Miércoles"
    THURSDAY = "THURSDAY", "Jueves"
    FRIDAY = "FRIDAY", "Viernes"
    SATURDAY = "SATURDAY", "Sábado"
    SUNDAY = "SUNDAY", "Domingo"
