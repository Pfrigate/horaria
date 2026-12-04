"""Validación de integridad de los datos *antes* de llamar al motor.

No reimplementa reglas de optimización (R001–R009, S001): solo comprueba que la entrada sea
representable en el modelo del solver. Los avisos señalan datos que el motor ignora.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from horario_cpsat.dominio import DURACIONES, TURNOS, generar_timeslots

from integrations.solver.dto import ProblemInput
from integrations.solver.exceptions import InvalidSolverOptions
from integrations.solver.mapper import SOLVER_TO_WEEKDAY, WEEKDAY_TO_SOLVER
from integrations.solver.options import normalize_hard_options

ERROR, WARNING = "error", "warning"


@dataclass(frozen=True)
class ValidationIssue:
    level: str
    code: str
    message: str
    ref: str | None = None

    def as_dict(self):
        return {"level": self.level, "code": self.code, "message": self.message, "ref": self.ref}


@dataclass
class ValidationReport:
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def errors(self):
        return [i for i in self.issues if i.level == ERROR]

    @property
    def warnings(self):
        return [i for i in self.issues if i.level == WARNING]

    @property
    def ok(self) -> bool:
        return not self.errors

    def add(self, level, code, message, ref=None):
        self.issues.append(ValidationIssue(level, code, message, ref))

    def as_dict(self):
        return {"errors": [i.as_dict() for i in self.errors], "warnings": [i.as_dict() for i in self.warnings]}


def validate(problem: ProblemInput) -> ValidationReport:
    r = ValidationReport()
    try:
        normalize_hard_options(
            {
                "turno_duro": problem.config.turno_duro,
                "disponibilidad_dura": problem.config.disponibilidad_dura,
                "conflicto_grupo": problem.config.conflicto_grupo,
                "modo_duras": problem.config.modo_duras,
            }
        )
    except InvalidSolverOptions as exc:
        r.add(ERROR, "INVALID_OPTIONS", str(exc))
    if problem.config.timeout_seconds <= 0:
        r.add(ERROR, "INVALID_TIMEOUT", "El tiempo límite debe ser positivo.")
    if problem.config.threads < 1:
        r.add(ERROR, "INVALID_THREADS", "Se requiere al menos un hilo.")

    if not problem.assignments:
        r.add(ERROR, "NO_ASSIGNMENTS", "No hay asignaciones académicas activas en el periodo.")
    if not problem.classrooms:
        r.add(ERROR, "NO_CLASSROOMS", "No hay salones activos.")

    for (b, c), n in Counter((c.building, c.code) for c in problem.classrooms).items():
        if n > 1:
            r.add(ERROR, "DUPLICATE_CLASSROOM", f"El salón {b}-{c} está repetido.", f"{b}-{c}")

    teachers = {t.id: t for t in problem.teachers}
    keys = Counter((a.subject_id, a.group_id, a.teacher_id) for a in problem.assignments)
    hours_by_teacher: dict[str, int] = defaultdict(int)
    for a in problem.assignments:
        ref = a.id
        if a.teacher_id not in teachers:
            r.add(ERROR, "UNKNOWN_TEACHER", "La asignación referencia un docente inactivo o inexistente.", ref)
        if a.shift not in TURNOS:
            r.add(ERROR, "INVALID_SHIFT", f"Turno '{a.shift}' no existe en el motor ({', '.join(TURNOS)}).", ref)
        if a.required_hours < 1:
            r.add(ERROR, "INVALID_HOURS", "Las horas requeridas deben ser al menos 1.", ref)
        if a.session_duration not in DURACIONES:
            r.add(
                ERROR,
                "INVALID_SESSION_DURATION",
                f"Duración de sesión {a.session_duration} h no tiene franjas en el motor (admite {DURACIONES}).",
                ref,
            )
        if keys[(a.subject_id, a.group_id, a.teacher_id)] > 1:
            r.add(ERROR, "DUPLICATE_ASSIGNMENT", "Asignación docente-materia-grupo duplicada.", ref)
        if a.classroom_id:
            r.add(WARNING, "CLASSROOM_PREFERENCE_IGNORED",
                  "El motor no admite salón fijo por asignación; el salón indicado no se impone.", ref)
        hours_by_teacher[a.teacher_id] += a.required_hours

    for t in problem.teachers:
        for b in t.availability:
            if b.end <= b.start:
                r.add(ERROR, "INVALID_AVAILABILITY", "Bloque de disponibilidad con fin <= inicio.", t.id)
            elif b.weekday not in WEEKDAY_TO_SOLVER:
                r.add(WARNING, "WEEKEND_AVAILABILITY_IGNORED",
                      f"El motor no programa en {b.weekday}; el bloque se ignora.", t.id)
        if hours_by_teacher.get(t.id) and not any(b.available for b in t.availability):
            r.add(WARNING, "TEACHER_WITHOUT_AVAILABILITY",
                  f"{t.label} no tiene disponibilidad registrada: el motor lo considera no disponible "
                  f"(R005) en todas sus sesiones.", t.id)
        if t.max_hours_per_week and hours_by_teacher.get(t.id, 0) > t.max_hours_per_week:
            r.add(WARNING, "TEACHER_WEEKLY_HOURS_EXCEEDED",
                  f"{t.label}: {hours_by_teacher[t.id]} h asignadas > máximo {t.max_hours_per_week} h "
                  f"(el motor no aplica este máximo).", t.id)

    _check_time_slots(problem, r)
    return r


def _check_time_slots(problem: ProblemInput, r: ValidationReport):
    """Si la institución definió franjas, avisa de franjas del motor que quedan fuera de ellas."""
    if not problem.time_slots:
        return
    shifts = {a.shift for a in problem.assignments}
    covered: dict[str, list[tuple]] = defaultdict(list)
    for s in problem.time_slots:
        covered[s.weekday].append((s.start, s.end))
    outside = set()
    for ts in generar_timeslots():
        if ts.turno not in shifts:
            continue
        wd = SOLVER_TO_WEEKDAY[ts.dia_semana]
        if not any(a <= ts.hora_inicio and ts.hora_fin <= b for a, b in covered.get(wd, [])):
            outside.add(f"{wd} {ts.hora_inicio:%H:%M}-{ts.hora_fin:%H:%M}")
    if outside:
        sample = ", ".join(sorted(outside)[:5])
        r.add(WARNING, "SOLVER_SLOTS_OUTSIDE_INSTITUTION",
              f"{len(outside)} franjas del motor no están cubiertas por las franjas institucionales "
              f"(el motor usa su rejilla fija). Ej.: {sample}")
