"""Traducción DTO -> objetos de horario_cpsat (Docente, Materia, Salon, Reglas, OpcionesSolver).

Claves: el solver relaciona entidades por *strings* (R002 por nombre de docente, R006 por
nombre_materia, R007/R009/S001 por grupo). Para que dos docentes homónimos o dos materias con el
mismo nombre no se fusionen, se usan los UUID de Django como claves opacas y se conserva el
mapa inverso para reconstruir el horario.
"""

from __future__ import annotations

from dataclasses import dataclass

from horario_cpsat import Docente, Materia, OpcionesSolver, Reglas, Salon
from horario_cpsat.dominio import DIAS_SEMANA

from integrations.solver.dto import WEEKDAYS, AvailabilityBlock, ProblemInput
from integrations.solver.options import normalize_hard_options

# MONDAY..FRIDAY -> LUNES..VIERNES (en el orden del propio solver). Sábado/domingo no existen en el motor.
WEEKDAY_TO_SOLVER = dict(zip(WEEKDAYS, DIAS_SEMANA))
SOLVER_TO_WEEKDAY = {v: k for k, v in WEEKDAY_TO_SOLVER.items()}


@dataclass
class MappedProblem:
    materias: list[Materia]
    docentes: list[Docente]
    salones: list[Salon]
    reglas: Reglas
    opciones: OpcionesSolver
    timeout_seconds: float
    # (nombre_materia, grupo, docente_asignado) -> assignment_id
    assignment_by_key: dict[tuple[str, str, str], str]
    # (edificio, numero_interior) -> classroom_id
    classroom_by_salon: dict[tuple[str, str], str]


def _minutes(t) -> int:
    return t.hour * 60 + t.minute


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _merge(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[list[int]] = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def _subtract(base: list[tuple[int, int]], cuts: list[tuple[int, int]]) -> list[tuple[int, int]]:
    result = base
    for ca, cb in _merge(cuts):
        nxt = []
        for a, b in result:
            if cb <= a or ca >= b:
                nxt.append((a, b))
                continue
            if a < ca:
                nxt.append((a, ca))
            if cb < b:
                nxt.append((cb, b))
        result = nxt
    return result


def availability_to_solver(blocks: tuple[AvailabilityBlock, ...]) -> dict[str, list[dict[str, str]]]:
    """Formato de Docente.disponibilidad: {"LUNES": [{"inicio": "07:00", "fin": "14:00"}]}.

    Bloques AVAILABLE del mismo día contiguos o solapados se fusionan (el solver exige que la
    franja quepa en *un* bloque); después se restan los UNAVAILABLE. Días sin bloques se omiten,
    que en el solver significa "no disponible ese día"."""
    per_day: dict[str, dict[str, list]] = {}
    for b in blocks:
        if b.weekday not in WEEKDAY_TO_SOLVER:
            continue
        slot = per_day.setdefault(b.weekday, {"yes": [], "no": []})
        slot["yes" if b.available else "no"].append((_minutes(b.start), _minutes(b.end)))
    out: dict[str, list[dict[str, str]]] = {}
    for weekday in WEEKDAYS:
        if weekday not in per_day:
            continue
        intervals = _subtract(_merge(per_day[weekday]["yes"]), per_day[weekday]["no"])
        intervals = [(a, b) for a, b in intervals if b > a]
        if intervals:
            out[WEEKDAY_TO_SOLVER[weekday]] = [{"inicio": _hhmm(a), "fin": _hhmm(b)} for a, b in intervals]
    return out


def to_solver(problem: ProblemInput) -> MappedProblem:
    opts = normalize_hard_options(
        {
            "turno_duro": problem.config.turno_duro,
            "disponibilidad_dura": problem.config.disponibilidad_dura,
            "conflicto_grupo": problem.config.conflicto_grupo,
            "modo_duras": problem.config.modo_duras,
        }
    )
    docentes = [Docente(nombre=t.id, disponibilidad=availability_to_solver(t.availability)) for t in problem.teachers]
    salones = [Salon(edificio=c.building, numero_interior=c.code) for c in problem.classrooms]
    materias = []
    assignment_by_key = {}
    for a in problem.assignments:
        materias.append(
            Materia(
                nombre_materia=a.subject_id,
                grupo=a.group_id,
                horas_por_semana=a.required_hours,
                programa_educativo=a.educational_program,
                bloque_hora=a.session_duration,
                turno=a.shift,
                docente_asignado=a.teacher_id,
            )
        )
        assignment_by_key[(a.subject_id, a.group_id, a.teacher_id)] = a.id
    return MappedProblem(
        materias=materias,
        docentes=docentes,
        salones=salones,
        reglas=Reglas(
            turno_duro=opts["turno_duro"],
            disponibilidad_dura=opts["disponibilidad_dura"],
            conflicto_grupo=opts["conflicto_grupo"],
        ),
        opciones=OpcionesSolver(
            modo_duras=opts["modo_duras"], hilos=problem.config.threads, semilla=problem.config.seed
        ),
        timeout_seconds=problem.config.timeout_seconds,
        assignment_by_key=assignment_by_key,
        classroom_by_salon={(c.building, c.code): c.id for c in problem.classrooms},
    )
