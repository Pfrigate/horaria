"""Estructuras planas de entrada/salida. Los ids son strings opacos (UUID de Django)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time

# Días del backend (apps.common.models.Weekday). La traducción al solver está en mapper.py.
WEEKDAYS = ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY")


@dataclass(frozen=True)
class AvailabilityBlock:
    weekday: str
    start: time
    end: time
    available: bool = True


@dataclass(frozen=True)
class TeacherData:
    id: str
    label: str
    availability: tuple[AvailabilityBlock, ...] = ()
    max_hours_per_day: int | None = None
    max_hours_per_week: int | None = None


@dataclass(frozen=True)
class ClassroomData:
    id: str
    building: str
    code: str
    label: str = ""


@dataclass(frozen=True)
class AssignmentData:
    id: str
    teacher_id: str
    subject_id: str
    subject_label: str
    group_id: str
    group_label: str
    educational_program: str
    shift: str
    required_hours: int
    session_duration: int
    classroom_id: str | None = None


@dataclass(frozen=True)
class TimeSlotData:
    weekday: str
    start: time
    end: time


@dataclass(frozen=True)
class SolverConfig:
    timeout_seconds: float = 60
    threads: int = 8
    seed: int = 0
    turno_duro: bool = False
    disponibilidad_dura: bool = False
    conflicto_grupo: bool = False
    modo_duras: str = "estricto"

    @property
    def uses_advanced_constraints(self) -> bool:
        return self.turno_duro or self.disponibilidad_dura or self.conflicto_grupo or self.modo_duras != "estricto"


@dataclass(frozen=True)
class ProblemInput:
    teachers: tuple[TeacherData, ...]
    classrooms: tuple[ClassroomData, ...]
    assignments: tuple[AssignmentData, ...]
    config: SolverConfig = field(default_factory=SolverConfig)
    time_slots: tuple[TimeSlotData, ...] = ()


@dataclass(frozen=True)
class SessionResult:
    solver_session_id: int
    assignment_id: str
    teacher_id: str
    subject_id: str
    group_id: str
    classroom_id: str
    weekday: str
    start: time
    end: time
    duration: int
    timeslot_id: int
    shift: str


@dataclass
class SolverRunResult:
    status: str  # estado original del solver: OPTIMO, FACTIBLE, INFACTIBLE, MEJOR_INFACTIBLE, SIN_SOLUCION
    message: str
    score: str | None
    hard_score: int | None
    soft_score: int | None
    lower_bound_soft: int | None
    breakdown: dict
    explanation: list
    phases: list
    warnings: list
    seconds: float
    sessions: list[SessionResult]
    validation_warnings: list = field(default_factory=list)

    @property
    def has_schedule(self) -> bool:
        return self.score is not None and bool(self.sessions)

    @property
    def conflict_count(self) -> int:
        """Coincidencias de las reglas de nivel hard."""
        return sum(v["coincidencias"] for v in self.breakdown.values() if v["nivel"] == "hard")
