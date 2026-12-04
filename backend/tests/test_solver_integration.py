"""Correspondencia modelos Django <-> horario_cpsat y ejecución real del motor."""

import datetime as dt

import pytest
from horario_cpsat import Docente, Materia, OpcionesSolver, Reglas, Salon, construir_problema, resolver_horario
from horario_cpsat.dominio import split_sesiones
from horario_cpsat.reglas import NOMBRES

from integrations.solver import adapter, mapper, validator
from integrations.solver.dto import (
    AssignmentData,
    AvailabilityBlock,
    ClassroomData,
    ProblemInput,
    SolverConfig,
    TeacherData,
    TimeSlotData,
)
from integrations.solver.exceptions import InvalidSolverOptions, SolverExecutionError, SolverValidationError
from integrations.solver.options import normalize_hard_options, normalize_soft_options

T = dt.time


def full_week(start=7, end=14):
    return tuple(AvailabilityBlock(d, T(start), T(end)) for d in ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"))


def small_problem(**config):
    return ProblemInput(
        teachers=(TeacherData("t1", "Ana", full_week()), TeacherData("t2", "Beto", full_week())),
        classrooms=(ClassroomData("c1", "A", "101"), ClassroomData("c2", "A", "102")),
        assignments=(
            AssignmentData("a1", "t1", "s1", "Mate", "g1", "1A", "ING", "MATUTINO", 4, 2),
            AssignmentData("a2", "t2", "s2", "Prog", "g1", "1A", "ING", "MATUTINO", 3, 1),
            AssignmentData("a3", "t1", "s1", "Mate", "g2", "1B", "ING", "MATUTINO", 2, 2),
        ),
        config=SolverConfig(timeout_seconds=20, threads=1, **config),
    )


# ------------------------------------------------------------------ matriz de correspondencia


def test_mapping_matrix_materia_docente_salon():
    p = small_problem(turno_duro=True, conflicto_grupo=True, modo_duras="penalizado")
    m = mapper.to_solver(p)
    assert m.materias[0] == Materia(nombre_materia="s1", grupo="g1", horas_por_semana=4, programa_educativo="ING",
                                    bloque_hora=2, turno="MATUTINO", docente_asignado="t1")
    assert m.docentes[0] == Docente(
        nombre="t1",
        disponibilidad={d: [{"inicio": "07:00", "fin": "14:00"}] for d in ("LUNES", "MARTES", "MIERCOLES", "JUEVES",
                                                                           "VIERNES")},
    )
    assert m.salones == [Salon("A", "101"), Salon("A", "102")]
    assert m.reglas == Reglas(turno_duro=True, disponibilidad_dura=False, conflicto_grupo=True)
    assert m.opciones == OpcionesSolver(modo_duras="penalizado", hilos=1, semilla=0)
    assert m.assignment_by_key[("s1", "g2", "t1")] == "a3"
    assert m.classroom_by_salon[("A", "102")] == "c2"


def test_weekday_mapping_uses_solver_days():
    assert mapper.WEEKDAY_TO_SOLVER == {"MONDAY": "LUNES", "TUESDAY": "MARTES", "WEDNESDAY": "MIERCOLES",
                                        "THURSDAY": "JUEVES", "FRIDAY": "VIERNES"}


def test_availability_merge_and_subtract():
    blocks = (
        AvailabilityBlock("MONDAY", T(7), T(10)),
        AvailabilityBlock("MONDAY", T(10), T(14)),  # contiguo: se fusiona
        AvailabilityBlock("MONDAY", T(11), T(12), available=False),
        AvailabilityBlock("TUESDAY", T(15, 30), T(18)),
        AvailabilityBlock("SATURDAY", T(7), T(12)),  # el motor no tiene sábado
        AvailabilityBlock("WEDNESDAY", T(8), T(9), available=False),  # solo negativo: día no disponible
    )
    assert mapper.availability_to_solver(blocks) == {
        "LUNES": [{"inicio": "07:00", "fin": "11:00"}, {"inicio": "12:00", "fin": "14:00"}],
        "MARTES": [{"inicio": "15:30", "fin": "18:00"}],
    }
    assert mapper.availability_to_solver(()) == {}


def test_session_count_matches_solver_split():
    p = small_problem()
    m = mapper.to_solver(p)
    problema = construir_problema(m.materias, m.docentes, m.salones)
    expected = sum(len(split_sesiones(a.required_hours, a.session_duration)) for a in p.assignments)
    assert len(problema.sesiones) == expected == 2 + 3 + 1


def test_hard_options_semantics():
    assert normalize_hard_options({}) == {"turno_duro": False, "disponibilidad_dura": False,
                                          "conflicto_grupo": False, "modo_duras": "estricto"}
    with pytest.raises(InvalidSolverOptions):
        normalize_hard_options({"peso_r006": 3})
    with pytest.raises(InvalidSolverOptions):
        normalize_hard_options({"modo_duras": "flexible"})
    with pytest.raises(InvalidSolverOptions):
        normalize_hard_options({"turno_duro": "si"})
    with pytest.raises(InvalidSolverOptions):
        normalize_soft_options({"R006": 2})


# ------------------------------------------------------------------ validador


def test_validator_errors_and_warnings():
    p = ProblemInput(
        teachers=(TeacherData("t1", "Ana", (), max_hours_per_week=2),),
        classrooms=(ClassroomData("c1", "A", "1"), ClassroomData("c2", "A", "1")),
        assignments=(
            AssignmentData("a1", "t1", "s1", "M", "g1", "G", "P", "NOCTURNO", 4, 3, classroom_id="c1"),
            AssignmentData("a2", "tX", "s2", "M", "g1", "G", "P", "MATUTINO", 1, 1),
        ),
        time_slots=(TimeSlotData("MONDAY", T(7), T(8)),),
    )
    r = validator.validate(p)
    codes = {i.code for i in r.errors}
    assert codes == {"DUPLICATE_CLASSROOM", "INVALID_SHIFT", "INVALID_SESSION_DURATION", "UNKNOWN_TEACHER"}
    warnings = {i.code for i in r.warnings}
    assert {"CLASSROOM_PREFERENCE_IGNORED", "TEACHER_WITHOUT_AVAILABILITY", "TEACHER_WEEKLY_HOURS_EXCEEDED",
            "SOLVER_SLOTS_OUTSIDE_INSTITUTION"} <= warnings
    with pytest.raises(SolverValidationError):
        adapter.run(p)


def test_validator_empty_problem():
    r = validator.validate(ProblemInput((), (), ()))
    assert {i.code for i in r.errors} == {"NO_ASSIGNMENTS", "NO_CLASSROOMS"}


# ------------------------------------------------------------------ equivalencia y ejecución real


@pytest.mark.solver
def test_adapter_equals_direct_solver_call():
    """El adaptador produce exactamente lo mismo que llamar al motor con objetos construidos a mano."""
    p = small_problem()
    via_adapter = adapter.run(p)

    disp = {d: [{"inicio": "07:00", "fin": "14:00"}] for d in ("LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES")}
    materias = [
        Materia("s1", "g1", 4, "ING", 2, "MATUTINO", "t1"),
        Materia("s2", "g1", 3, "ING", 1, "MATUTINO", "t2"),
        Materia("s1", "g2", 2, "ING", 2, "MATUTINO", "t1"),
    ]
    directo = resolver_horario(
        construir_problema(materias, [Docente("t1", disp), Docente("t2", disp)], [Salon("A", "101"), Salon("A", "102")]),
        20, reglas=Reglas(), opciones=OpcionesSolver(hilos=1, semilla=0),
    )
    assert via_adapter.status == directo.resultado.estado == "OPTIMO"
    assert via_adapter.score == str(directo.score)
    ev = directo.resultado.evaluacion
    assert via_adapter.breakdown == {
        r: {"nombre": NOMBRES[r], "nivel": ev.reglas.nivel(r), "coincidencias": c} for r, c in ev.coincidencias.items()
    }
    assert len(via_adapter.sessions) == len(directo.sesiones) == 6


@pytest.mark.solver
def test_solver_result_roundtrip_to_ids():
    p = small_problem()
    res = adapter.run(p)
    assert res.has_schedule and res.hard_score == 0
    ids = {(s.assignment_id, s.teacher_id, s.subject_id, s.group_id) for s in res.sessions}
    assert ids == {("a1", "t1", "s1", "g1"), ("a2", "t2", "s2", "g1"), ("a3", "t1", "s1", "g2")}
    for s in res.sessions:
        assert s.classroom_id in {"c1", "c2"}
        assert s.weekday in {"MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"}
        assert (dt.datetime.combine(dt.date.min, s.end) - dt.datetime.combine(dt.date.min, s.start)).seconds == \
            s.duration * 3600
        assert s.shift == "MATUTINO" and T(7) <= s.start and s.end <= T(14)
    assert res.conflict_count == 0
    assert set(res.breakdown) == {f"R00{i}" for i in range(1, 10)}


@pytest.mark.solver
def test_conflicto_grupo_adds_s001_and_infeasible_states():
    res = adapter.run(small_problem(conflicto_grupo=True))
    assert "S001" in res.breakdown and res.breakdown["S001"]["nivel"] == "hard"
    # Un docente sin disponibilidad con disponibilidad dura: el motor lo declara INFACTIBLE (sin horario)
    p = small_problem(disponibilidad_dura=True)
    p = ProblemInput(teachers=(TeacherData("t1", "Ana", ()), p.teachers[1]), classrooms=p.classrooms,
                     assignments=p.assignments, config=p.config)
    res = adapter.run(p)
    assert res.status == "INFACTIBLE" and not res.has_schedule and res.score is None


def test_solver_exceptions_are_wrapped():
    def boom(*a, **k):
        raise RuntimeError("fallo interno")

    with pytest.raises(SolverExecutionError, match="fallo interno"):
        adapter.run(small_problem(), solve=boom)
