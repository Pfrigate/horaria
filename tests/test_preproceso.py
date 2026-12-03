"""Pruebas P-T01–P-T08 de time.md §10.3."""

import pytest

from horario_cpsat.datos import (
    cargar_datos_json,
    disponibilidad_por_turnos,
    normalizar_hora,
    normalizar_texto,
    normalizar_turno,
)
from horario_cpsat.dominio import DIAS_SEMANA, construir_problema, generar_timeslots, split_sesiones


@pytest.mark.parametrize(
    ("horas", "bloque", "esperado"),
    [(5, 2, [2, 2, 1]), (3, 2, [2, 1]), (4, 1, [1, 1, 1, 1]), (1, 2, [1]), (4, 3, [3, 1]), (0, 2, [])],
)
def test_p_t01_split_sesiones(horas, bloque, esperado):
    assert split_sesiones(horas, bloque) == esperado


def test_p_t02_bloque_cero_se_rechaza_en_vez_de_colgarse():
    with pytest.raises(ValueError):
        split_sesiones(3, 0)


def test_p_t03_generar_timeslots():
    franjas = generar_timeslots()
    assert len(franjas) == 130
    assert all(sum(1 for t in franjas if t.dia_semana == d) == 26 for d in DIAS_SEMANA)
    lunes_mat = [t for t in franjas if t.id <= 7]
    assert [t.hora_inicio.hour for t in lunes_mat] == list(range(7, 14))
    assert all(t.dia_semana == "LUNES" and t.turno == "MATUTINO" and t.duracion_horas == 1 for t in lunes_mat)
    assert not any(t.hora_inicio.hour == 13 and t.duracion_horas == 2 for t in franjas)


def test_p_t04_normalizar_texto():
    assert normalizar_texto("CANO HERNÁNDEZ JOSEFA ") == "cano hernandez josefa"


def test_p_t05_normalizar_hora():
    assert normalizar_hora("07:00:00") == "07:00"
    assert normalizar_hora("N/A") is None
    assert normalizar_hora("7:00") is None


def test_p_t06_turno_cli():
    assert [normalizar_turno(v) for v in ("M", "V", None, "")] == [
        "MATUTINO",
        "VESPERTINO",
        "VESPERTINO",
        "VESPERTINO",
    ]


def test_p_t07_disponibilidad_por_defecto():
    vespertino = disponibilidad_por_turnos({"VESPERTINO"})
    assert set(vespertino) == set(DIAS_SEMANA)
    assert vespertino["LUNES"] == [{"inicio": "13:00", "fin": "21:00"}]
    assert disponibilidad_por_turnos(set())["VIERNES"] == [
        {"inicio": "07:00", "fin": "14:00"},
        {"inicio": "13:00", "fin": "21:00"},
    ]


def test_p_t08_datos_reales(datos_reales):
    materias, docentes, salones = cargar_datos_json(datos_reales, verbose=False)
    problema = construir_problema(materias, docentes, salones)
    assert len(materias) == 225
    assert len(problema.sesiones) == 946
    assert len(docentes) == 47
    assert len({m.docente_asignado for m in materias}) == 44
    assert len(salones) == 68
