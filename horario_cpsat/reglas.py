"""Semántica de las reglas R001–R009 (`src/constraints.py` @ 51e33cc).

Las funciones auxiliares replican las del `ConstraintProvider` para que el
evaluador de referencia y el modelo CP-SAT usen las mismas condiciones de
infracción. `Reglas` recoge las decisiones de negocio todavía abiertas
(time.md §11.2); sus valores por defecto reproducen el Timefold actual.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

TIME_FMT = "%H:%M"

# Nombres de `as_constraint`: se conservan para que la explicación del score
# se pueda comparar línea a línea con `SolutionManager.explain` de Timefold.
NOMBRES = {
    "R001": "Conflicto de salón",
    "R002": "Conflicto de docente",
    "R003": "Sesión fuera de turno",
    "R004": "Duración de sesión inválida",
    "R005": "Docente no disponible",
    "R006": "Máximo 2 horas materia por día",
    "R007": "Grupo en múltiples salones",
    "R008": "Distribución de grupos por salón",
    "R009": "Cambio de salón en sesiones consecutivas",
    "S001": "Conflicto de grupo",
}

REGLAS_BASE = ("R001", "R002", "R003", "R004", "R005", "R006", "R007", "R008", "R009")
SIEMPRE_DURAS = frozenset({"R001", "R002", "R004", "S001"})


@dataclass(frozen=True)
class Reglas:
    """Decisiones pendientes de confirmación. Por defecto, equivalencia con Timefold."""

    turno_duro: bool = False  # P001: R003 pasa al nivel hard
    disponibilidad_dura: bool = False  # P002: R005 pasa al nivel hard
    conflicto_grupo: bool = False  # P003 / S001: un grupo no puede tener dos sesiones a la vez

    def activas(self) -> tuple[str, ...]:
        return REGLAS_BASE + (("S001",) if self.conflicto_grupo else ())

    def nivel(self, regla: str) -> str:
        if regla == "R003":
            return "hard" if self.turno_duro else "soft"
        if regla == "R005":
            return "hard" if self.disponibilidad_dura else "soft"
        return "hard" if regla in SIEMPRE_DURAS else "soft"


def hora_a_minutos(valor) -> int:
    if hasattr(valor, "hour") and hasattr(valor, "minute"):
        return int(valor.hour) * 60 + int(valor.minute)
    hora_txt, minuto_txt = str(valor).split(":", 1)
    return int(hora_txt) * 60 + int(minuto_txt)


def en_rango_disponibilidad(disponibilidad: dict[str, list[dict[str, str]]], timeslot) -> bool:
    """R005: la franja cabe entera en **un** bloque del día; los bloques no se fusionan.

    `strptime` estricto como en el original: un bloque con segundos lanza ValueError.
    """
    inicio_sesion = hora_a_minutos(timeslot.hora_inicio)
    fin_sesion = hora_a_minutos(timeslot.hora_fin)
    for bloque in disponibilidad.get(timeslot.dia_semana, []):
        inicio = hora_a_minutos(datetime.strptime(bloque["inicio"], TIME_FMT).time())
        fin = hora_a_minutos(datetime.strptime(bloque["fin"], TIME_FMT).time())
        if inicio <= inicio_sesion and fin_sesion <= fin:
            return True
    return False


def horarios_se_solapan(t1, t2) -> bool:
    """R001/R002: mismo día e intervalos semiabiertos que se cruzan (tocarse no es solaparse)."""
    if t1.dia_semana != t2.dia_semana:
        return False
    inicio1, fin1 = hora_a_minutos(t1.hora_inicio), hora_a_minutos(t1.hora_fin)
    inicio2, fin2 = hora_a_minutos(t2.hora_inicio), hora_a_minutos(t2.hora_fin)
    return inicio1 < fin2 and inicio2 < fin1


def son_consecutivas(t1, t2) -> bool:
    """R009: una franja termina cuando empieza la otra. No mira el día (lo iguala el join)."""
    inicio1, fin1 = hora_a_minutos(t1.hora_inicio), hora_a_minutos(t1.hora_fin)
    inicio2, fin2 = hora_a_minutos(t2.hora_inicio), hora_a_minutos(t2.hora_fin)
    return fin1 == inicio2 or fin2 == inicio1
