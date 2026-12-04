"""Dominio académico. La correspondencia con el solver está en docs/matriz_correspondencia.md."""

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from apps.common.models import InstitutionScopedModel, Weekday


class Shift(models.TextChoices):
    """Turnos del solver (horario_cpsat.dominio.TURNOS). Materia.turno."""

    MATUTINO = "MATUTINO", "Matutino"
    VESPERTINO = "VESPERTINO", "Vespertino"


class AcademicPeriod(InstitutionScopedModel):
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=40)
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-start_date"]
        constraints = [models.UniqueConstraint(fields=["institution", "code"], name="uniq_period_code")]
        verbose_name = "periodo académico"
        verbose_name_plural = "periodos académicos"

    def clean(self):
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Debe ser posterior a la fecha de inicio."})

    def __str__(self):
        return f"{self.name} ({self.code})"


class AcademicGroup(InstitutionScopedModel):
    academic_period = models.ForeignKey(AcademicPeriod, on_delete=models.PROTECT, related_name="groups")
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=40, help_text="Materia.grupo (etiqueta).")
    grade_or_semester = models.CharField(max_length=40, blank=True)
    student_count = models.PositiveIntegerField(default=0)
    # Requeridos por el solver (Materia.turno y Materia.programa_educativo):
    shift = models.CharField(max_length=16, choices=Shift.choices, help_text="Materia.turno")
    educational_program = models.CharField(max_length=80, help_text="Materia.programa_educativo")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["institution", "academic_period", "code"], name="uniq_group_code")
        ]
        verbose_name = "grupo académico"
        verbose_name_plural = "grupos académicos"

    def __str__(self):
        return self.code


class Subject(InstitutionScopedModel):
    name = models.CharField(max_length=200)
    code = models.CharField(max_length=40)
    description = models.TextField(blank=True)
    hours_per_week = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    session_duration = models.PositiveIntegerField(
        default=1,
        validators=[MinValueValidator(1)],
        help_text="Materia.bloque_hora: duración de cada sesión en horas (el solver solo tiene franjas de 1 y 2 h).",
    )
    sessions_per_week = models.PositiveIntegerField(
        default=0, help_text="Informativo. El solver divide las horas por bloque_hora (split_sesiones)."
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [models.UniqueConstraint(fields=["institution", "code"], name="uniq_subject_code")]
        verbose_name = "materia"

    def __str__(self):
        return f"{self.name} ({self.code})"


class Teacher(InstitutionScopedModel):
    employee_number = models.CharField(max_length=40)
    first_name = models.CharField(max_length=120)
    last_name = models.CharField(max_length=120)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    max_hours_per_day = models.PositiveIntegerField(null=True, blank=True, help_text="No lo aplica el solver.")
    max_hours_per_week = models.PositiveIntegerField(null=True, blank=True, help_text="No lo aplica el solver.")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["last_name", "first_name"]
        constraints = [
            models.UniqueConstraint(fields=["institution", "employee_number"], name="uniq_teacher_employee_number")
        ]
        verbose_name = "docente"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()

    def __str__(self):
        return self.full_name


class ClassroomType(models.TextChoices):
    CLASSROOM = "CLASSROOM", "Aula"
    LABORATORY = "LABORATORY", "Laboratorio"
    OTHER = "OTHER", "Otro"


class Classroom(InstitutionScopedModel):
    name = models.CharField(max_length=120)
    building = models.CharField(max_length=40, help_text="Salon.edificio")
    code = models.CharField(max_length=40, help_text="Salon.numero_interior")
    capacity = models.PositiveIntegerField(default=0, help_text="No lo aplica el solver.")
    classroom_type = models.CharField(max_length=16, choices=ClassroomType.choices, default=ClassroomType.CLASSROOM)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["building", "code"]
        constraints = [
            models.UniqueConstraint(fields=["institution", "building", "code"], name="uniq_classroom_code")
        ]
        verbose_name = "salón"
        verbose_name_plural = "salones"

    def __str__(self):
        return f"{self.building}-{self.code}"


class TeachingAssignment(InstitutionScopedModel):
    """Una fila = una Materia del solver (materia × grupo × docente)."""

    academic_period = models.ForeignKey(AcademicPeriod, on_delete=models.PROTECT, related_name="assignments")
    teacher = models.ForeignKey(Teacher, on_delete=models.PROTECT, related_name="assignments")
    subject = models.ForeignKey(Subject, on_delete=models.PROTECT, related_name="assignments")
    academic_group = models.ForeignKey(AcademicGroup, on_delete=models.PROTECT, related_name="assignments")
    classroom = models.ForeignKey(
        Classroom, on_delete=models.SET_NULL, null=True, blank=True, related_name="assignments",
        help_text="Preferencia informativa: el solver no admite salón fijo por asignación.",
    )
    required_hours = models.PositiveIntegerField(
        validators=[MinValueValidator(1)], help_text="Materia.horas_por_semana"
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["academic_group__code", "subject__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["academic_period", "teacher", "subject", "academic_group"], name="uniq_teaching_assignment"
            )
        ]
        verbose_name = "asignación académica"
        verbose_name_plural = "asignaciones académicas"

    def clean(self):
        errors = {}
        for field in ("academic_period", "teacher", "subject", "academic_group", "classroom"):
            obj = getattr(self, field, None)
            if obj is not None and obj.institution_id != self.institution_id:
                errors[field] = "Pertenece a otra institución."
        group = getattr(self, "academic_group", None)
        if group is not None and group.academic_period_id != self.academic_period_id:
            errors["academic_group"] = "El grupo no pertenece al periodo indicado."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.subject} · {self.academic_group} · {self.teacher}"


class TimeSlot(InstitutionScopedModel):
    """Franjas institucionales. Las franjas del solver son fijas (generar_timeslots); estas se usan
    para validar/advertir y para el frontend."""

    weekday = models.CharField(max_length=10, choices=Weekday.choices)
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["weekday", "start_time"]
        constraints = [
            models.UniqueConstraint(fields=["institution", "weekday", "start_time", "end_time"], name="uniq_time_slot"),
            models.CheckConstraint(condition=models.Q(end_time__gt=models.F("start_time")), name="time_slot_order"),
        ]
        verbose_name = "franja horaria"
        verbose_name_plural = "franjas horarias"

    def __str__(self):
        return f"{self.weekday} {self.start_time:%H:%M}-{self.end_time:%H:%M}"
