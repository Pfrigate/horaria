"""Traducción del resultado del solver (HorarioUniversidad + ResultadoSolver) a DTOs."""

from __future__ import annotations

from dataclasses import asdict

from horario_cpsat import HorarioUniversidad, explicar_restricciones_incumplidas
from horario_cpsat.reglas import NOMBRES

from integrations.solver.dto import SessionResult, SolverRunResult
from integrations.solver.exceptions import SolverExecutionError
from integrations.solver.mapper import SOLVER_TO_WEEKDAY, MappedProblem


def breakdown(resultado) -> dict:
    """Mismo formato que el 'desglose' de la CLI: {regla: {nombre, nivel, coincidencias}}."""
    ev = getattr(resultado, "evaluacion", None)
    if ev is None:
        return {}
    return {
        regla: {"nombre": NOMBRES[regla], "nivel": ev.reglas.nivel(regla), "coincidencias": n}
        for regla, n in ev.coincidencias.items()
    }


def parse(solucion: HorarioUniversidad, mapped: MappedProblem) -> SolverRunResult:
    r = solucion.resultado
    if r is None:
        raise SolverExecutionError("El solver no devolvió ResultadoSolver.")
    sessions: list[SessionResult] = []
    if solucion.score is not None:
        for s in solucion.sesiones:
            if s.timeslot is None or s.salon is None:
                raise SolverExecutionError(f"Sesión {s.id} sin franja o salón en un resultado con score.")
            key = (s.nombre_materia, s.grupo, s.docente_asignado)
            sessions.append(
                SessionResult(
                    solver_session_id=s.id,
                    assignment_id=mapped.assignment_by_key[key],
                    teacher_id=s.docente_asignado,
                    subject_id=s.nombre_materia,
                    group_id=s.grupo,
                    classroom_id=mapped.classroom_by_salon[(s.salon.edificio, s.salon.numero_interior)],
                    weekday=SOLVER_TO_WEEKDAY[s.timeslot.dia_semana],
                    start=s.timeslot.hora_inicio,
                    end=s.timeslot.hora_fin,
                    duration=s.duracion_horas,
                    timeslot_id=s.timeslot.id,
                    shift=s.timeslot.turno,
                )
            )
    explanation = (
        [list(x) for x in explicar_restricciones_incumplidas(solucion)] if r.evaluacion is not None else []
    )
    return SolverRunResult(
        status=r.estado,
        message=r.mensaje,
        score=str(solucion.score) if solucion.score is not None else None,
        hard_score=solucion.score.hard_score if solucion.score is not None else None,
        soft_score=solucion.score.soft_score if solucion.score is not None else None,
        lower_bound_soft=r.cota_inferior_soft,
        breakdown=breakdown(r),
        explanation=explanation,
        phases=[asdict(f) for f in r.fases],
        warnings=list(r.advertencias),
        seconds=round(r.segundos, 3),
        sessions=sessions,
    )
