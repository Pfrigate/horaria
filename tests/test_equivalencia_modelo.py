"""Equivalencia de reglas (time.md §10.5): para asignaciones fijas, cada término
del modelo CP-SAT debe dar el mismo número de coincidencias que el evaluador."""

import random
from collections import Counter

import pytest
from conftest import TS, DISP_TOTAL
from ortools.sat.python import cp_model

from horario_cpsat.dominio import Docente, Materia, Salon, construir_problema
from horario_cpsat.evaluador import evaluar
from horario_cpsat.modelo_salones import construir_modelo_salones
from horario_cpsat.modelo_tiempos import LIBRE, construir_modelo_tiempos
from horario_cpsat.preparacion import preparar
from horario_cpsat.reglas import Reglas


def instancia_mixta():
    """Ejercita todas las reglas: bloques de 2 h, una duración inválida (3 h),
    nombres de materia repetidos entre grupos, un docente sin entrada de
    disponibilidad y otro con dos entradas del mismo nombre."""
    materias = [
        Materia("CALCULO", "G1", 5, "P", 2, "MATUTINO", "d1"),
        Materia("CALCULO", "G2", 3, "P", 2, "VESPERTINO", "d2"),
        Materia("FISICA", "G1", 3, "P", 1, "MATUTINO", "d2"),
        Materia("QUIMICA", "G2", 4, "P", 1, "VESPERTINO", "d3"),
        Materia("TALLER", "G3", 3, "P", 3, "MATUTINO", "d1"),
        Materia("INGLES", "G3", 2, "P", 2, "MATUTINO", "d4"),
    ]
    docentes = [
        Docente("d1", {"LUNES": [{"inicio": "07:00", "fin": "12:00"}], "MARTES": [{"inicio": "13:00", "fin": "21:00"}]}),
        Docente("d2", DISP_TOTAL),
        Docente("d4", DISP_TOTAL),
        Docente("d4", {"MIERCOLES": [{"inicio": "07:00", "fin": "09:00"}]}),
    ]
    salones = [Salon("A", "1"), Salon("A", "2"), Salon("A", "3")]
    return construir_problema(materias, docentes, salones)


def _resolver(modelo, objetivo=None):
    if objetivo is not None:
        modelo.minimize(objetivo)
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    estado = solver.solve(modelo)
    assert estado == cp_model.OPTIMAL
    return solver


def _valor(solver, expr):
    return expr if isinstance(expr, int) else solver.value(expr)


@pytest.mark.parametrize("semilla", range(25))
def test_terminos_del_modelo_igualan_al_evaluador(semilla):
    rng = random.Random(semilla)
    problema = instancia_mixta()
    reglas = Reglas(conflicto_grupo=True)
    prep = preparar(problema, reglas, estricto=False)
    salones = problema.salones

    # Asignación aleatoria concentrada en dos días para provocar muchos choques.
    franja_de, salon_de = {}, {}
    for b in prep.bloques:
        opciones = [t for t in b.candidatas if TS[t].dia_semana in ("LUNES", "MARTES")]
        for s in b.sesiones:
            franja_de[s.id] = rng.choice(opciones)
            salon_de[s.id] = rng.randrange(len(salones))

    mt = construir_modelo_tiempos(prep, n_salones=len(salones), modo_grupo=LIBRE, limitar_carga=False)
    for b in prep.bloques:
        cuenta = Counter(franja_de[s.id] for s in b.sesiones)
        for t in b.candidatas:
            mt.modelo.add(mt.x[b.indice, t] == cuenta.get(t, 0))
    s1 = _resolver(mt.modelo)
    calculado = {r: _valor(s1, e) for r, e in mt.terminos.items()}

    sesiones = problema.sesiones
    ms = construir_modelo_salones(sesiones, franja_de, len(salones), prep.rejilla, reglas, estricto=False)
    for i, s in enumerate(sesiones):
        for r in range(len(salones)):
            ms.modelo.add(ms.y[i, r] == int(salon_de[s.id] == r))
    s2 = _resolver(ms.modelo, ms.hard + ms.soft)  # fija los literales «mismo salón» de R009
    calculado.update({r: _valor(s2, e) for r, e in ms.terminos.items()})

    for s in sesiones:
        s.timeslot = TS[franja_de[s.id]]
        s.salon = salones[salon_de[s.id]]
    evaluacion = evaluar(sesiones, problema.docentes, reglas)

    assert set(calculado) == set(evaluacion.coincidencias)
    assert calculado == evaluacion.coincidencias
