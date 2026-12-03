"""Evaluador de score de referencia (time.md §10.6).

Recorre los pares de sesiones con los mismos joins y filtros que las Constraint
Streams de Timefold, sin fórmulas cerradas. Es deliberadamente literal: sirve de
oráculo para comprobar que el objetivo del modelo CP-SAT coincide con el score.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Hashable, Iterable
from dataclasses import dataclass
from itertools import combinations

from .dominio import ClassSession, Docente, HardSoftScore
from .reglas import (
    NOMBRES,
    Reglas,
    en_rango_disponibilidad,
    horarios_se_solapan,
    son_consecutivas,
)


@dataclass
class Evaluacion:
    coincidencias: dict[str, int]  # id de regla -> número de penalizaciones
    reglas: Reglas
    score: HardSoftScore

    def explicar(self) -> list[tuple[str, str]]:
        """[(nombre_restricción, score)] de las reglas incumplidas, como en la CLI original."""
        resultado = []
        for regla, n in self.coincidencias.items():
            if n == 0:
                continue
            texto = f"{-n}hard/0soft" if self.reglas.nivel(regla) == "hard" else f"0hard/{-n}soft"
            resultado.append((NOMBRES[regla], texto))
        return sorted(resultado)


def _pares(
    sesiones: Iterable[ClassSession],
    clave: Callable[[ClassSession], Hashable],
    condicion: Callable[[ClassSession, ClassSession], bool],
) -> int:
    """Equivalente a `for_each_unique_pair(Joiners.equal(clave)).filter(condicion)`."""
    cubetas: dict[Hashable, list[ClassSession]] = defaultdict(list)
    for sesion in sesiones:
        cubetas[clave(sesion)].append(sesion)
    return sum(
        1
        for miembros in cubetas.values()
        for a, b in combinations(miembros, 2)
        if condicion(a, b)
    )


def evaluar(
    sesiones: list[ClassSession],
    docentes: list[Docente],
    reglas: Reglas | None = None,
) -> Evaluacion:
    reglas = reglas or Reglas()
    # `for_each` descarta las entidades con alguna variable sin asignar.
    asignadas = [s for s in sesiones if s.timeslot is not None and s.salon is not None]

    def dia(s: ClassSession) -> str:
        return s.timeslot.dia_semana

    def solapan(a: ClassSession, b: ClassSession) -> bool:
        return horarios_se_solapan(a.timeslot, b.timeslot)

    docentes_por_nombre: dict[str, list[Docente]] = defaultdict(list)
    for docente in docentes:
        docentes_por_nombre[docente.nombre].append(docente)

    coincidencias = {
        "R001": _pares(asignadas, lambda s: (s.salon, dia(s)), solapan),
        "R002": _pares(asignadas, lambda s: (s.docente_asignado, dia(s)), solapan),
        "R003": sum(
            1 for s in asignadas if s.turno_materia.upper() != s.timeslot.turno.upper()
        ),
        "R004": sum(1 for s in asignadas if s.duracion_horas != s.timeslot.duracion_horas),
        # El join con Docente produce una coincidencia por cada docente con ese nombre;
        # si no hay ninguno, la sesión no se penaliza.
        "R005": sum(
            1
            for s in asignadas
            for d in docentes_por_nombre.get(s.docente_asignado, ())
            if not en_rango_disponibilidad(d.disponibilidad, s.timeslot)
        ),
        "R006": _pares(
            asignadas,
            lambda s: (s.nombre_materia, dia(s)),
            lambda a, b: a.duracion_horas + b.duracion_horas > 2,
        ),
        "R007": _pares(asignadas, lambda s: s.grupo, lambda a, b: a.salon != b.salon),
        "R008": _pares(asignadas, lambda s: (dia(s), s.salon), lambda a, b: a.grupo != b.grupo),
        "R009": _pares(
            asignadas,
            lambda s: (s.grupo, dia(s)),
            lambda a, b: a.salon != b.salon and son_consecutivas(a.timeslot, b.timeslot),
        ),
    }
    if reglas.conflicto_grupo:
        coincidencias["S001"] = _pares(asignadas, lambda s: (s.grupo, dia(s)), solapan)

    hard = sum(n for r, n in coincidencias.items() if reglas.nivel(r) == "hard")
    soft = sum(n for r, n in coincidencias.items() if reglas.nivel(r) == "soft")
    return Evaluacion(coincidencias, reglas, HardSoftScore(-hard, -soft))
