import os
from pathlib import Path

import pytest

from horario_cpsat.dominio import DIAS_SEMANA, ClassSession, Docente, Salon, generar_timeslots

TS = {ts.id: ts for ts in generar_timeslots()}
DISP_TOTAL = {dia: [{"inicio": "07:00", "fin": "21:00"}] for dia in DIAS_SEMANA}
A101 = Salon("A", "101")
B201 = Salon("B", "201")


def sesion(
    id_,
    ts_id,
    salon=A101,
    *,
    grupo="G1",
    docente="D1",
    materia=None,
    duracion=None,
    turno=None,
) -> ClassSession:
    """Sesión ya asignada. Por defecto, turno y duración coinciden con la franja."""
    ts = TS[ts_id]
    return ClassSession(
        id=id_,
        nombre_materia=materia or f"M{id_}",
        grupo=grupo,
        programa_educativo="P",
        docente_asignado=docente,
        turno_materia=turno or ts.turno,
        duracion_horas=duracion or ts.duracion_horas,
        timeslot=ts,
        salon=salon,
    )


def docentes(*nombres, disponibilidad=None) -> list[Docente]:
    return [Docente(n, DISP_TOTAL if disponibilidad is None else disponibilidad) for n in nombres]


@pytest.fixture
def datos_reales() -> Path:
    ruta = Path(
        os.environ.get(
            "HORARIOS_DATOS",
            Path(__file__).resolve().parents[2] / "Horarios (2)" / "Horarios" / "data",
        )
    )
    if not (ruta / "asignacion.json").exists():
        pytest.skip(f"no se encontraron los datos reales en {ruta} (define HORARIOS_DATOS)")
    return ruta
