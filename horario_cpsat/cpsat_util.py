"""Piezas comunes de los modelos CP-SAT."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

Expr = cp_model.LinearExprT


@dataclass
class ParametrosCpSat:
    hilos: int = 8
    semilla: int = 0
    log: bool = False


@dataclass
class InfoFase:
    nombre: str
    estado: str = "NO_EJECUTADA"
    hard: int | None = None
    soft: int | None = None
    cota_soft: int | None = None
    segundos: float = 0.0
    notas: list[str] = field(default_factory=list)

    def resumen(self) -> str:
        partes = [f"{self.nombre}: {self.estado}"]
        if self.hard is not None:
            partes.append(f"hard={self.hard}")
        if self.soft is not None:
            partes.append(f"soft={self.soft}")
        if self.cota_soft is not None and self.soft is not None and self.cota_soft < self.soft:
            partes.append(f"cota={self.cota_soft}")
        partes.append(f"{self.segundos:.1f} s")
        texto = " | ".join(partes)
        return texto + "".join(f"\n      · {nota}" for nota in self.notas)


def suma(variables: list, coeficientes: list[int] | None = None) -> Expr:
    if not variables:
        return 0
    if coeficientes is None:
        return cp_model.LinearExpr.sum(variables)
    return cp_model.LinearExpr.weighted_sum(variables, coeficientes)


def combinaciones_2(modelo: cp_model.CpModel, valor: Expr, maximo: int, nombre: str) -> Expr:
    """Variable igual a C(valor, 2) = valor·(valor−1)/2, con `valor` en [0, maximo]."""
    if maximo < 2:
        return 0
    v = modelo.new_int_var(0, maximo, f"{nombre}_n")
    modelo.add(v == valor)
    c2 = modelo.new_int_var(0, maximo * (maximo - 1) // 2, f"{nombre}_c2")
    modelo.add_element(v, [k * (k - 1) // 2 for k in range(maximo + 1)], c2)
    return c2


def pares_solapados(
    modelo: cp_model.CpModel,
    inicios: list,
    previos: list,
    max_inicios: int,
    max_previos: int,
    nombre: str,
) -> Expr:
    """Pares exactos de intervalos que se solapan en una celda de un recurso.

    Cada par solapado se cuenta una sola vez, en la celda donde empieza la sesión
    posterior: C(inicios, 2) + inicios · previos, donde `previos` son las sesiones
    que cubren la celda y empezaron antes. Vale para duraciones mixtas.
    """
    if max_inicios == 0 or max_inicios + max_previos <= 1:
        return 0
    terminos: list = []
    st = modelo.new_int_var(0, max_inicios, f"{nombre}_ini")
    modelo.add(st == suma(inicios))
    c2 = combinaciones_2(modelo, st, max_inicios, nombre)
    if not isinstance(c2, int):
        terminos.append(c2)
    if max_previos > 0 and previos:
        pv = modelo.new_int_var(0, max_previos, f"{nombre}_prev")
        modelo.add(pv == suma(previos))
        producto = modelo.new_int_var(0, max_inicios * max_previos, f"{nombre}_prod")
        modelo.add_multiplication_equality(producto, [st, pv])
        terminos.append(producto)
    return suma(terminos)


def _es_cero(expr: Expr) -> bool:
    return isinstance(expr, int) and expr == 0


def _nuevo_solver(parametros: ParametrosCpSat, segundos: float) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.5, segundos)
    solver.parameters.num_workers = parametros.hilos
    solver.parameters.random_seed = parametros.semilla
    solver.parameters.log_search_progress = parametros.log
    return solver


def _fijar_hint(modelo: cp_model.CpModel, solver: cp_model.CpSolver) -> None:
    modelo.clear_hints()
    for i in range(len(modelo.proto.variables)):
        var = modelo.get_int_var_from_proto_index(i)
        modelo.add_hint(var, solver.value(var))


def resolver_lexicografico(
    modelo: cp_model.CpModel,
    hard: Expr,
    soft: Expr,
    *,
    segundos: float,
    parametros: ParametrosCpSat,
    info: InfoFase,
    cota_soft: int | None = None,
) -> cp_model.CpSolver | None:
    """Minimiza `hard` y, con `hard` fijado en su mejor valor, minimiza `soft`.

    CP-SAT no tiene objetivos lexicográficos; dos resoluciones encadenadas evitan
    elegir un peso W que mezcle niveles (time.md §9.1). La segunda arranca con la
    solución de la primera como hint.
    """
    t0 = time.perf_counter()
    solver: cp_model.CpSolver | None = None
    hard_optimo = True

    if not _es_cero(hard):
        modelo.minimize(hard)
        solver = _nuevo_solver(parametros, segundos * 0.5)
        estado = solver.solve(modelo)
        if estado not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            info.estado = solver.status_name(estado)
            info.segundos = time.perf_counter() - t0
            return None
        hard_optimo = estado == cp_model.OPTIMAL
        valor_hard = round(solver.objective_value)
        modelo.add(hard <= valor_hard)
        _fijar_hint(modelo, solver)
        if not hard_optimo:
            info.notas.append(f"nivel hard sin demostrar óptimo (cota {solver.best_objective_bound:.0f})")

    if cota_soft is not None and cota_soft > 0 and not _es_cero(soft):
        modelo.add(soft >= cota_soft)  # cota válida: ayuda a CP-SAT a cerrar la prueba

    if _es_cero(soft):
        modelo.clear_objective()
    else:
        modelo.minimize(soft)
    restante = segundos - (time.perf_counter() - t0)
    solver_soft = _nuevo_solver(parametros, restante)
    estado = solver_soft.solve(modelo)
    info.segundos = time.perf_counter() - t0
    if estado not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        if solver is None:
            info.estado = solver_soft.status_name(estado)
            return None
        # El hint de la fase hard es una solución válida: usarla aunque no mejore soft.
        info.estado = "FEASIBLE"
        info.hard = int(solver.value(hard)) if not _es_cero(hard) else 0
        info.soft = int(solver.value(soft)) if not _es_cero(soft) else 0
        return solver

    info.estado = solver_soft.status_name(estado)
    if estado == cp_model.OPTIMAL and not hard_optimo:
        info.estado = "FEASIBLE"
    info.hard = 0 if _es_cero(hard) else int(solver_soft.value(hard))
    info.soft = 0 if _es_cero(soft) else int(solver_soft.value(soft))
    if not _es_cero(soft):
        info.cota_soft = max(0, math.ceil(solver_soft.best_objective_bound - 1e-6))
    return solver_soft
