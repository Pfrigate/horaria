"""Cota inferior del nivel soft para cualquier solución factible (hard = 0).

Relajación: se quitan salones, grupos y R006; solo quedan, por docente, sus
sesiones sin solaparse (R002) en franjas que no violen reglas duras. Así el
problema se separa en un subproblema pequeño por docente que minimiza R003 + R005
(las que estén en el nivel soft). Como el resto de reglas blandas son >= 0, la
suma de óptimos acota por abajo el soft de toda solución factible: es la versión
exacta del déficit de 78 puntos estimado en time.md §4.8.

Si el subproblema de un docente es infactible, ninguna solución tiene hard = 0.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict
from dataclasses import dataclass

from ortools.sat.python import cp_model

from .cpsat_util import ParametrosCpSat, suma
from .modelo_tiempos import bloques_por_docente
from .preparacion import REGLAS_POR_FRANJA, Bloque, Preparacion


@dataclass
class CotaInferior:
    valor: int | None  # None si algún docente es infactible
    exacta: bool  # todos los subproblemas se resolvieron al óptimo
    docente_infactible: str | None = None
    segundos: float = 0.0


def calcular_cota(prep: Preparacion, *, segundos: float, parametros: ParametrosCpSat) -> CotaInferior:
    t0 = time.perf_counter()
    por_docente = bloques_por_docente(prep)
    total, exacta = 0, True
    for i, (docente, bloques) in enumerate(sorted(por_docente.items())):
        restante = segundos - (time.perf_counter() - t0)
        presupuesto = max(0.5, restante / (len(por_docente) - i))
        valor, optimo = _cota_docente(prep, bloques, presupuesto, parametros)
        if valor is None:
            return CotaInferior(None, True, docente, time.perf_counter() - t0)
        total += valor
        exacta = exacta and optimo
    return CotaInferior(total, exacta, None, time.perf_counter() - t0)


def _cota_docente(
    prep: Preparacion, bloques: list[Bloque], segundos: float, parametros: ParametrosCpSat
) -> tuple[int | None, bool]:
    reglas = prep.reglas
    duras = [r for r in REGLAS_POR_FRANJA if reglas.nivel(r) == "hard"]
    blandas = [r for r in REGLAS_POR_FRANJA if reglas.nivel(r) == "soft"]
    modelo = cp_model.CpModel()
    por_celda: dict[int, list] = defaultdict(list)
    objetivo_vars, objetivo_coefs = [], []
    for b in bloques:
        candidatas = [t for t in b.candidatas if not any(b.costos[r][t] for r in duras)]
        if len(candidatas) < b.n:
            return None, True
        variables = []
        for t in candidatas:
            v = modelo.new_bool_var(f"x_{b.indice}_{t}")
            variables.append(v)
            for k in prep.rejilla.cubre[t]:
                por_celda[k].append(v)
            coste = sum(b.costos[r][t] for r in blandas)
            if coste:
                objetivo_vars.append(v)
                objetivo_coefs.append(coste)
        modelo.add(suma(variables) == b.n)
    for variables in por_celda.values():
        if len(variables) > 1:
            modelo.add_at_most_one(variables)
    modelo.minimize(suma(objetivo_vars, objetivo_coefs))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = segundos
    solver.parameters.num_workers = parametros.hilos
    solver.parameters.random_seed = parametros.semilla
    estado = solver.solve(modelo)
    if estado == cp_model.INFEASIBLE:
        return None, True
    if estado == cp_model.OPTIMAL:
        return round(solver.objective_value), True
    return max(0, math.ceil(solver.best_objective_bound - 1e-6)), False
