from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from apps.common.models import InstitutionScopedModel, TimeStampedModel, Weekday


class SchedulingConfiguration(InstitutionScopedModel):
    academic_period = models.ForeignKey("academics.AcademicPeriod", on_delete=models.PROTECT,
                                        related_name="scheduling_configurations")
    name = models.CharField(max_length=120)
    solver_timeout_seconds = models.PositiveIntegerField(default=60, validators=[MinValueValidator(1)])
    solver_threads = models.PositiveIntegerField(default=8, validators=[MinValueValidator(1), MaxValueValidator(64)])
    random_seed = models.IntegerField(default=0)
    hard_constraints_options = models.JSONField(
        default=dict, blank=True,
        help_text='{"turno_duro": bool, "disponibilidad_dura": bool, "conflicto_grupo": bool, '
                  '"modo_duras": "estricto"|"penalizado"}',
    )
    soft_constraints_options = models.JSONField(
        default=dict, blank=True, help_text="Reservado: el motor actual no tiene parámetros soft."
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "configuración de generación"
        verbose_name_plural = "configuraciones de generación"

    def clean(self):
        from integrations.solver.exceptions import InvalidSolverOptions
        from integrations.solver.options import normalize_hard_options, normalize_soft_options

        try:
            self.hard_constraints_options = normalize_hard_options(self.hard_constraints_options)
            self.soft_constraints_options = normalize_soft_options(self.soft_constraints_options)
        except InvalidSolverOptions as exc:
            raise ValidationError(str(exc)) from exc

    def __str__(self):
        return self.name


class GenerationStatus(models.TextChoices):
    PENDING = "PENDING", "Pendiente"
    RUNNING = "RUNNING", "En ejecución"
    COMPLETED = "COMPLETED", "Completada"
    FAILED = "FAILED", "Fallida"
    CANCELLED = "CANCELLED", "Cancelada"


ACTIVE_GENERATION_STATES = (GenerationStatus.PENDING, GenerationStatus.RUNNING)


class SolverStatus(models.TextChoices):
    """Estado matemático devuelto por horario_cpsat (ResultadoSolver.estado), sin traducir."""

    OPTIMO = "OPTIMO"
    FACTIBLE = "FACTIBLE"
    INFACTIBLE = "INFACTIBLE"
    MEJOR_INFACTIBLE = "MEJOR_INFACTIBLE"
    SIN_SOLUCION = "SIN_SOLUCION"


class ScheduleGeneration(InstitutionScopedModel):
    """Una ejecución del solver. `status` = procesamiento (Celery); `solver_status` = resultado del motor."""

    academic_period = models.ForeignKey("academics.AcademicPeriod", on_delete=models.PROTECT, related_name="generations")
    configuration = models.ForeignKey(SchedulingConfiguration, on_delete=models.PROTECT, related_name="generations")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    status = models.CharField(max_length=12, choices=GenerationStatus.choices, default=GenerationStatus.PENDING)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    execution_time_ms = models.PositiveIntegerField(null=True, blank=True)
    solver_status = models.CharField(max_length=20, choices=SolverStatus.choices, blank=True)
    score = models.CharField(max_length=40, blank=True)
    conflict_count = models.PositiveIntegerField(null=True, blank=True)
    error_message = models.TextField(blank=True)
    solver_metadata = models.JSONField(default=dict, blank=True)
    celery_task_id = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # Política de concurrencia: una sola generación en curso por institución y periodo.
            models.UniqueConstraint(
                fields=["institution", "academic_period"],
                condition=models.Q(status__in=["PENDING", "RUNNING"]),
                name="one_active_generation_per_period",
            )
        ]
        verbose_name = "generación de horario"
        verbose_name_plural = "generaciones de horario"

    def __str__(self):
        return f"{self.academic_period} · {self.status} · {self.solver_status or '-'}"


class ScheduleStatus(models.TextChoices):
    DRAFT = "DRAFT", "Borrador"
    PUBLISHED = "PUBLISHED", "Publicado"
    ARCHIVED = "ARCHIVED", "Archivado"


class Schedule(InstitutionScopedModel):
    """Versión inmutable de un horario. Cada generación con horario crea una versión nueva."""

    academic_period = models.ForeignKey("academics.AcademicPeriod", on_delete=models.PROTECT, related_name="schedules")
    generation = models.OneToOneField(ScheduleGeneration, on_delete=models.PROTECT, related_name="schedule")
    name = models.CharField(max_length=160)
    version = models.PositiveIntegerField()
    status = models.CharField(max_length=12, choices=ScheduleStatus.choices, default=ScheduleStatus.DRAFT)
    score = models.CharField(max_length=40, blank=True)
    schedule_data = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["institution", "academic_period", "version"], name="uniq_schedule_version")
        ]
        verbose_name = "horario"

    def __str__(self):
        return f"{self.name} v{self.version}"


class ScheduleSession(TimeStampedModel):
    schedule = models.ForeignKey(Schedule, on_delete=models.CASCADE, related_name="sessions")
    teaching_assignment = models.ForeignKey("academics.TeachingAssignment", on_delete=models.PROTECT, related_name="+")
    teacher = models.ForeignKey("academics.Teacher", on_delete=models.PROTECT, related_name="+")
    subject = models.ForeignKey("academics.Subject", on_delete=models.PROTECT, related_name="+")
    academic_group = models.ForeignKey("academics.AcademicGroup", on_delete=models.PROTECT, related_name="+")
    classroom = models.ForeignKey("academics.Classroom", on_delete=models.PROTECT, related_name="+")
    weekday = models.CharField(max_length=10, choices=Weekday.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    duration = models.PositiveSmallIntegerField(help_text="Horas")
    solver_timeslot_id = models.PositiveIntegerField()
    shift = models.CharField(max_length=16)

    class Meta:
        ordering = ["weekday", "start_time"]
        indexes = [
            models.Index(fields=["schedule", "teacher"]),
            models.Index(fields=["schedule", "academic_group"]),
            models.Index(fields=["schedule", "classroom"]),
        ]
        verbose_name = "sesión de horario"
        verbose_name_plural = "sesiones de horario"
