from django.core.exceptions import ValidationError
from django.db import models

from apps.common.models import InstitutionScopedModel, Weekday


class AvailabilityType(models.TextChoices):
    AVAILABLE = "AVAILABLE", "Disponible"
    UNAVAILABLE = "UNAVAILABLE", "No disponible"


class TeacherAvailability(InstitutionScopedModel):
    """Se traduce a Docente.disponibilidad: bloques AVAILABLE fusionados por día menos los UNAVAILABLE."""

    teacher = models.ForeignKey("academics.Teacher", on_delete=models.CASCADE, related_name="availability")
    weekday = models.CharField(max_length=10, choices=Weekday.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    availability_type = models.CharField(
        max_length=12, choices=AvailabilityType.choices, default=AvailabilityType.AVAILABLE
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["teacher", "weekday", "start_time"]
        constraints = [
            models.CheckConstraint(condition=models.Q(end_time__gt=models.F("start_time")), name="availability_order"),
        ]
        verbose_name = "disponibilidad docente"
        verbose_name_plural = "disponibilidades docentes"

    def clean(self):
        if self.teacher_id and self.teacher.institution_id != self.institution_id:
            raise ValidationError({"teacher": "Pertenece a otra institución."})

    def __str__(self):
        return f"{self.teacher} {self.weekday} {self.start_time:%H:%M}-{self.end_time:%H:%M} {self.availability_type}"
