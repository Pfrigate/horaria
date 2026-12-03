"""Modelo de dominio y construcción del problema.

Replica `src/models.py` y `src/problem_builder.py` del motor Timefold
(commit 51e33cc) sin depender de Timefold: mismos nombres de clases y campos,
para que la CLI y la tarea Celery puedan cambiar de motor sin tocar los datos.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta

DIAS_SEMANA = ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES"]  # R010
TURNOS = {  # R011: ventanas fijas en el código; la ruta SaaS no lee tenants.Turno
    "MATUTINO": (time(hour=7, minute=0), time(hour=14, minute=0)),
    "VESPERTINO": (time(hour=14, minute=0), time(hour=21, minute=0)),
}
DURACIONES = (1, 2)  # R012


@dataclass(frozen=True)
class Docente:
    nombre: str
    disponibilidad: dict[str, list[dict[str, str]]]


@dataclass(frozen=True)
class Salon:
    edificio: str
    numero_interior: str

    @property
    def codigo(self) -> str:
        return f"{self.edificio}-{self.numero_interior}"


@dataclass(frozen=True)
class Materia:
    nombre_materia: str
    grupo: str
    horas_por_semana: int
    programa_educativo: str
    bloque_hora: int
    turno: str
    docente_asignado: str


@dataclass(frozen=True)
class Timeslot:
    id: int
    dia_semana: str
    hora_inicio: time
    hora_fin: time
    turno: str
    duracion_horas: int


@dataclass
class ClassSession:
    id: int
    nombre_materia: str
    grupo: str
    programa_educativo: str
    docente_asignado: str
    turno_materia: str
    duracion_horas: int
    timeslot: Timeslot | None = None
    salon: Salon | None = None


@dataclass(frozen=True, order=True)
class HardSoftScore:
    """Score de dos niveles con la misma semántica que `HardSoftScore` de Timefold.

    `order=True` compara (hard, soft) de forma lexicográfica: mayor es mejor.
    """

    hard_score: int
    soft_score: int

    def is_feasible(self) -> bool:
        return self.hard_score >= 0

    def __str__(self) -> str:
        return f"{self.hard_score}hard/{self.soft_score}soft"


@dataclass
class HorarioUniversidad:
    timeslots: list[Timeslot]
    salones: list[Salon]
    docentes: list[Docente]
    sesiones: list[ClassSession]
    score: HardSoftScore | None = None
    # Diagnóstico de CP-SAT (estado, cota inferior, fases). Solo lo rellena el solver.
    resultado: object | None = field(default=None, compare=False)


def split_sesiones(horas_por_semana: int, bloque_hora: int) -> list[int]:
    """R013: divide la carga semanal en sesiones de `bloque_hora` horas (y restos de 1 h).

    Con `bloque_hora < 1` el original entraba en un bucle infinito; aquí se rechaza.
    """
    if horas_por_semana > 0 and bloque_hora < 1:
        raise ValueError(
            f"bloque_hora debe ser >= 1 (recibido {bloque_hora}); "
            "con 0 la división en sesiones no termina"
        )
    sesiones: list[int] = []
    restante = horas_por_semana
    while restante > 0:
        duracion = bloque_hora if restante >= bloque_hora else 1
        sesiones.append(duracion)
        restante -= duracion
    return sesiones


def generar_timeslots() -> list[Timeslot]:
    """R010–R012: 130 franjas, mismos ids y orden que `generar_timeslots()` de Timefold."""
    timeslots: list[Timeslot] = []
    next_id = 1
    for dia in DIAS_SEMANA:
        for turno, (inicio_turno, fin_turno) in TURNOS.items():
            for duracion in DURACIONES:
                inicio_dt = datetime.combine(datetime.today(), inicio_turno)
                fin_dt = datetime.combine(datetime.today(), fin_turno)
                while inicio_dt + timedelta(hours=duracion) <= fin_dt:
                    fin_sesion = inicio_dt + timedelta(hours=duracion)
                    timeslots.append(
                        Timeslot(
                            id=next_id,
                            dia_semana=dia,
                            hora_inicio=inicio_dt.time(),
                            hora_fin=fin_sesion.time(),
                            turno=turno,
                            duracion_horas=duracion,
                        )
                    )
                    next_id += 1
                    inicio_dt += timedelta(hours=1)
    return timeslots


def generar_sesiones(materias: list[Materia]) -> list[ClassSession]:
    sesiones: list[ClassSession] = []
    next_id = 1
    for materia in materias:
        for duracion in split_sesiones(materia.horas_por_semana, materia.bloque_hora):
            sesiones.append(
                ClassSession(
                    id=next_id,
                    nombre_materia=materia.nombre_materia,
                    grupo=materia.grupo,
                    programa_educativo=materia.programa_educativo,
                    docente_asignado=materia.docente_asignado,
                    turno_materia=materia.turno,
                    duracion_horas=duracion,
                )
            )
            next_id += 1
    return sesiones


def construir_problema(
    materias: list[Materia],
    docentes: list[Docente],
    salones: list[Salon],
) -> HorarioUniversidad:
    return HorarioUniversidad(
        timeslots=generar_timeslots(),
        salones=salones,
        docentes=docentes,
        sesiones=generar_sesiones(materias),
    )
