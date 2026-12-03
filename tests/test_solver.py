"""Resolución completa: instancias pequeñas, inviabilidad (I-01…I-06) y opciones."""

import pytest
from conftest import DISP_TOTAL

from horario_cpsat.dominio import DIAS_SEMANA, Docente, Materia, Salon, construir_problema
from horario_cpsat.datos import cargar_datos_json
from horario_cpsat.evaluador import evaluar
from horario_cpsat.reglas import Reglas
from horario_cpsat.solver import OpcionesSolver, resolver_horario

RAPIDO = OpcionesSolver(hilos=4)
PENALIZADO = OpcionesSolver(modo_duras="penalizado", hilos=4)


def salones(n):
    return [Salon("A", str(100 + i)) for i in range(n)]


def resolver(materias, docentes, n_salones=10, segundos=20, reglas=None, opciones=RAPIDO):
    problema = construir_problema(materias, docentes, salones(n_salones))
    return resolver_horario(problema, segundos=segundos, reglas=reglas, opciones=opciones)


def comprobar_consistencia(solucion, reglas=None):
    r = solucion.resultado
    assert r.advertencias == []
    assert all(s.timeslot is not None and s.salon is not None for s in solucion.sesiones)
    assert evaluar(solucion.sesiones, solucion.docentes, reglas).score == solucion.score


def test_instancia_pequena_factible():
    materias = [
        Materia("CALCULO", "G1", 5, "P", 2, "MATUTINO", "ana"),
        Materia("CALCULO", "G2", 4, "P", 2, "VESPERTINO", "ana"),
        Materia("FISICA", "G1", 3, "P", 1, "MATUTINO", "luis"),
        Materia("FISICA", "G2", 3, "P", 1, "VESPERTINO", "luis"),
        Materia("QUIMICA", "G3", 4, "P", 1, "MATUTINO", "eva"),
    ]
    docentes = [
        Docente("ana", {d: [{"inicio": "07:00", "fin": "16:00"}] for d in DIAS_SEMANA}),
        Docente("luis", DISP_TOTAL),
        Docente("eva", {"LUNES": [{"inicio": "07:00", "fin": "09:00"}]}),
    ]
    solucion = resolver(materias, docentes)
    comprobar_consistencia(solucion)
    # eva solo puede dar 2 de sus 4 horas dentro de su disponibilidad: soft = -2 es óptimo.
    assert str(solucion.score) == "0hard/-2soft"
    assert solucion.resultado.estado == "OPTIMO"


def test_menos_salones_que_grupos_usa_cp_sat_en_salones():
    materias = [Materia(f"M{g}", f"G{g}", 3, "P", 1, "MATUTINO", f"d{g}") for g in range(5)]
    docentes = [Docente(f"d{g}", DISP_TOTAL) for g in range(5)]
    solucion = resolver(materias, docentes, n_salones=2)
    comprobar_consistencia(solucion)
    assert solucion.score.hard_score == 0
    assert solucion.resultado.estado in ("OPTIMO", "FACTIBLE")


def test_i01_bloque_de_tres_horas():
    materias = [Materia("X", "G1", 3, "P", 3, "MATUTINO", "d1")]
    docentes = [Docente("d1", DISP_TOTAL)]
    estricto = resolver(materias, docentes)
    assert estricto.resultado.estado == "INFACTIBLE" and estricto.score is None
    penalizado = resolver(materias, docentes, opciones=PENALIZADO)
    assert penalizado.resultado.estado == "MEJOR_INFACTIBLE"
    assert penalizado.score.hard_score == -1
    comprobar_consistencia(penalizado)


def test_i02_un_salon_y_71_sesiones():
    materias = [Materia(f"M{i}", f"G{i}", 1, "P", 1, "MATUTINO", f"d{i}") for i in range(71)]
    docentes = [Docente(f"d{i}", DISP_TOTAL) for i in range(71)]
    estricto = resolver(materias, docentes, n_salones=1)
    assert estricto.resultado.estado == "INFACTIBLE"
    penalizado = resolver(materias, docentes, n_salones=1, opciones=PENALIZADO)
    assert penalizado.score.hard_score == -1
    comprobar_consistencia(penalizado)


def test_i03_un_docente_con_71_sesiones():
    materias = [Materia(f"M{i}", f"G{i}", 1, "P", 1, "MATUTINO", "d1") for i in range(71)]
    docentes = [Docente("d1", DISP_TOTAL)]
    estricto = resolver(materias, docentes, n_salones=80)
    assert estricto.resultado.estado == "INFACTIBLE"
    assert "d1" in estricto.resultado.mensaje
    penalizado = resolver(materias, docentes, n_salones=80, opciones=PENALIZADO)
    assert penalizado.score.hard_score == -1
    comprobar_consistencia(penalizado)


def test_i04_turno_con_nombre_desconocido():
    materias = [Materia("X", "G1", 3, "P", 1, "MAÑANA", "d1")]
    solucion = resolver(materias, [Docente("d1", DISP_TOTAL)])
    assert str(solucion.score) == "0hard/-3soft"
    assert solucion.resultado.estado == "OPTIMO"


def test_i05_docente_sin_disponibilidad():
    materias = [Materia("X", "G1", 4, "P", 1, "MATUTINO", "d1")]
    solucion = resolver(materias, [Docente("d1", {})])
    assert str(solucion.score) == "0hard/-4soft"
    assert solucion.resultado.estado == "OPTIMO"


def test_turno_y_disponibilidad_duros():
    tarde = {d: [{"inicio": "14:00", "fin": "21:00"}] for d in DIAS_SEMANA}
    materias = [Materia("X", "G1", 2, "P", 1, "MATUTINO", "d1")]
    docentes = [Docente("d1", tarde)]
    solo_turno = resolver(materias, docentes, reglas=Reglas(turno_duro=True))
    assert str(solo_turno.score) == "0hard/-2soft"  # en turno, pagando disponibilidad
    assert all(s.timeslot.turno == "MATUTINO" for s in solo_turno.sesiones)
    ambos = resolver(materias, docentes, reglas=Reglas(turno_duro=True, disponibilidad_dura=True))
    assert ambos.resultado.estado == "INFACTIBLE"


def test_solape_de_grupo_permitido_salvo_con_s001():
    """Dos docentes del mismo grupo que solo pueden a la misma hora: Timefold lo
    admite en salones distintos (R007 = 1); con S001 es infactible."""
    una_hora = {"LUNES": [{"inicio": "07:00", "fin": "08:00"}]}
    materias = [
        Materia("X", "G1", 1, "P", 1, "MATUTINO", "d1"),
        Materia("Y", "G1", 1, "P", 1, "MATUTINO", "d2"),
    ]
    docentes = [Docente("d1", una_hora), Docente("d2", una_hora)]
    reglas = Reglas(disponibilidad_dura=True)
    solucion = resolver(materias, docentes, reglas=reglas)
    comprobar_consistencia(solucion, reglas)
    assert str(solucion.score) == "0hard/-1soft"
    assert solucion.resultado.estado == "OPTIMO"
    con_s001 = resolver(materias, docentes, reglas=Reglas(disponibilidad_dura=True, conflicto_grupo=True))
    assert con_s001.resultado.estado == "INFACTIBLE"


def test_i06_datos_reales(datos_reales):
    materias, docentes, salones_ = cargar_datos_json(datos_reales, verbose=False)
    problema = construir_problema(materias, docentes, salones_)
    solucion = resolver_horario(problema, segundos=120, opciones=OpcionesSolver(hilos=8))
    comprobar_consistencia(solucion)
    assert solucion.score.hard_score == 0
    assert solucion.score.soft_score <= -78  # cota de time.md §4.8
    assert solucion.resultado.cota_inferior_soft >= 78
    if solucion.resultado.estado == "OPTIMO":
        assert str(solucion.score) == "0hard/-88soft"


@pytest.mark.parametrize("segundos", [0])
def test_sin_sesiones(segundos):
    solucion = resolver([], [], segundos=segundos)
    assert str(solucion.score) == "0hard/0soft"
