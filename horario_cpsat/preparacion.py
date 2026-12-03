"""Datos precalculados que comparten los modelos CP-SAT.

- `Rejilla`: eje temporal discreto en celdas de 1 h (time.md §9.1). Se deriva de
  las franjas del problema, así que sigue a `TURNOS` si algún día cambia.
- `Bloque`: sesiones intercambiables (mismos atributos que puntúan). CP-SAT decide
  cuántas van a cada franja, no cuál, lo que elimina la simetría entre sesiones
  idénticas sin perder ninguna solución.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from .dominio import DIAS_SEMANA, ClassSession, Docente, HorarioUniversidad, Timeslot
from .reglas import Reglas, en_rango_disponibilidad, hora_a_minutos

REGLAS_POR_FRANJA = ("R003", "R004", "R005")  # dependen solo de (sesión, franja)


@dataclass
class Rejilla:
    franjas: dict[int, Timeslot]
    celdas: list[tuple[str, int]]  # (día, minuto de inicio) de cada hora
    cubre: dict[int, tuple[int, ...]]  # franja -> celdas que ocupa
    inicio: dict[int, int]  # franja -> celda donde empieza

    @classmethod
    def desde(cls, timeslots: list[Timeslot]) -> Rejilla:
        def orden_dia(dia: str) -> tuple[int, str]:
            return (DIAS_SEMANA.index(dia) if dia in DIAS_SEMANA else len(DIAS_SEMANA), dia)

        horas = {
            (ts.dia_semana, minuto)
            for ts in timeslots
            for minuto in range(hora_a_minutos(ts.hora_inicio), hora_a_minutos(ts.hora_fin), 60)
        }
        celdas = sorted(horas, key=lambda c: (orden_dia(c[0]), c[1]))
        indice = {celda: k for k, celda in enumerate(celdas)}
        cubre = {
            ts.id: tuple(
                indice[(ts.dia_semana, minuto)]
                for minuto in range(
                    hora_a_minutos(ts.hora_inicio), hora_a_minutos(ts.hora_fin), 60
                )
            )
            for ts in timeslots
        }
        return cls(
            franjas={ts.id: ts for ts in timeslots},
            celdas=celdas,
            cubre=cubre,
            inicio={ts_id: celdas_ts[0] for ts_id, celdas_ts in cubre.items()},
        )

    def dia(self, franja: int) -> str:
        return self.franjas[franja].dia_semana


@dataclass
class Bloque:
    indice: int
    sesiones: list[ClassSession]
    candidatas: list[int]  # franjas permitidas
    costos: dict[str, dict[int, int]] = field(default_factory=dict)  # regla -> franja -> n

    @property
    def muestra(self) -> ClassSession:
        return self.sesiones[0]

    @property
    def n(self) -> int:
        return len(self.sesiones)

    @property
    def duracion(self) -> int:
        return self.muestra.duracion_horas

    @property
    def docente(self) -> str:
        return self.muestra.docente_asignado

    @property
    def grupo(self) -> str:
        return self.muestra.grupo

    @property
    def nombre_materia(self) -> str:
        return self.muestra.nombre_materia

    def describir(self) -> str:
        return f"{self.nombre_materia} / {self.grupo} / {self.docente} ({self.n} × {self.duracion} h)"


@dataclass
class Preparacion:
    rejilla: Rejilla
    bloques: list[Bloque]
    reglas: Reglas
    estricto: bool
    sin_candidatas: list[Bloque]  # bloques sin ninguna franja posible (infactibles en estricto)


def costos_por_franja(
    sesion: ClassSession,
    ts: Timeslot,
    docentes_por_nombre: dict[str, list[Docente]],
) -> dict[str, int]:
    return {
        "R003": int(sesion.turno_materia.upper() != ts.turno.upper()),
        "R004": int(sesion.duracion_horas != ts.duracion_horas),
        "R005": sum(
            1
            for d in docentes_por_nombre.get(sesion.docente_asignado, ())
            if not en_rango_disponibilidad(d.disponibilidad, ts)
        ),
    }


def preparar(problema: HorarioUniversidad, reglas: Reglas, estricto: bool) -> Preparacion:
    """Agrupa las sesiones en bloques y calcula su dominio de franjas.

    R004 se modela como dominio: solo franjas de la misma duración. Es equivalente
    al castigo de Timefold porque una franja más larga nunca reduce otra penalización
    dura. Si la duración no existe en ninguna franja (bloque_hora >= 3), en modo
    estricto el bloque queda sin candidatas y en modo penalizado acepta cualquier
    franja pagando R004, como hacía Timefold.
    En modo estricto también se excluyen las franjas con coste en el nivel hard
    (R003/R005 cuando se declaran duras).
    """
    rejilla = Rejilla.desde(problema.timeslots)
    docentes_por_nombre: dict[str, list[Docente]] = defaultdict(list)
    for docente in problema.docentes:
        docentes_por_nombre[docente.nombre].append(docente)

    por_clave: dict[tuple, list[ClassSession]] = {}
    for s in problema.sesiones:
        clave = (s.nombre_materia, s.grupo, s.docente_asignado, s.turno_materia, s.duracion_horas)
        por_clave.setdefault(clave, []).append(s)

    duras = [r for r in REGLAS_POR_FRANJA if reglas.nivel(r) == "hard"]
    bloques: list[Bloque] = []
    sin_candidatas: list[Bloque] = []
    for indice, sesiones in enumerate(por_clave.values()):
        muestra = sesiones[0]
        misma_duracion = [ts for ts in problema.timeslots if ts.duracion_horas == muestra.duracion_horas]
        posibles = misma_duracion or ([] if estricto else list(problema.timeslots))
        costos: dict[str, dict[int, int]] = {r: {} for r in REGLAS_POR_FRANJA}
        candidatas = []
        for ts in posibles:
            c = costos_por_franja(muestra, ts, docentes_por_nombre)
            if estricto and any(c[r] for r in duras):
                continue
            candidatas.append(ts.id)
            for regla, valor in c.items():
                costos[regla][ts.id] = valor
        bloque = Bloque(indice, sesiones, candidatas, costos)
        bloques.append(bloque)
        if not candidatas:
            sin_candidatas.append(bloque)

    return Preparacion(rejilla, bloques, reglas, estricto, sin_candidatas)
