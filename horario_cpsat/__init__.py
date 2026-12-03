"""Motor de horarios con Google OR-Tools CP-SAT (migración del motor Timefold).

Especificación de referencia: time.md (auditoría de reglas R001–R046).
"""

from .dominio import (
    ClassSession,
    Docente,
    HardSoftScore,
    HorarioUniversidad,
    Materia,
    Salon,
    Timeslot,
    construir_problema,
)
from .evaluador import Evaluacion, evaluar
from .reglas import Reglas
from .solver import OpcionesSolver, ResultadoSolver, explicar_restricciones_incumplidas, resolver_horario

__all__ = [
    "ClassSession",
    "Docente",
    "Evaluacion",
    "HardSoftScore",
    "HorarioUniversidad",
    "Materia",
    "OpcionesSolver",
    "Reglas",
    "ResultadoSolver",
    "Salon",
    "Timeslot",
    "construir_problema",
    "evaluar",
    "explicar_restricciones_incumplidas",
    "resolver_horario",
]
