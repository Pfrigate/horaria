"""Fase 1: asignación de franjas (día + hora) a las sesiones.

Variables `x[b, t]`: cuántas sesiones del bloque `b` empiezan en la franja `t`
(booleana en modo estricto). Términos exactos: R002, R003, R004, R005, R006 y,
si está activa, S001. R001 depende del salón y se resuelve en la fase 2; aquí
solo se garantiza que haya salones suficientes en cada hora (`limitar_carga`).

`modo_grupo` decide qué hacer con dos sesiones simultáneas de un grupo, que
Timefold permite si están en salones distintos:

- "salon_base": se prohíben. Es la condición para dar a cada grupo un salón
  propio, lo que deja en 0 R007, R008 y R009 cuando hay un salón por grupo.
- "relajado": se permiten pagando n_g − 1 por grupo, el mínimo de R007 cuando un
  grupo usa dos salones. Con R001 = 0 eso es una relajación válida del problema
  completo, así que la cota de este modelo acota el score de cualquier horario.
- "libre": sin restricción ni coste.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ortools.sat.python import cp_model

from .cpsat_util import Expr, combinaciones_2, pares_solapados, suma
from .preparacion import REGLAS_POR_FRANJA, Bloque, Preparacion


SALON_BASE = "salon_base"
RELAJADO = "relajado"
LIBRE = "libre"


@dataclass
class ModeloTiempos:
    modelo: cp_model.CpModel
    x: dict[tuple[int, int], cp_model.IntVar]
    terminos: dict[str, Expr]  # regla -> expresión con su número exacto de coincidencias
    hard: Expr
    soft: Expr
    solape_grupo: dict[str, cp_model.IntVar]  # modo "relajado": grupo -> usa solapes


def construir_modelo_tiempos(
    prep: Preparacion,
    *,
    n_salones: int,
    modo_grupo: str,
    limitar_carga: bool = True,
) -> ModeloTiempos:
    modelo = cp_model.CpModel()
    rejilla = prep.rejilla
    reglas = prep.reglas

    x: dict[tuple[int, int], cp_model.IntVar] = {}
    for b in prep.bloques:
        for t in b.candidatas:
            if prep.estricto or b.n == 1:
                x[b.indice, t] = modelo.new_bool_var(f"x_{b.indice}_{t}")
            else:
                x[b.indice, t] = modelo.new_int_var(0, b.n, f"x_{b.indice}_{t}")
        modelo.add(suma([x[b.indice, t] for t in b.candidatas]) == b.n)  # R014

    terminos: dict[str, Expr] = {}
    for regla in REGLAS_POR_FRANJA:
        variables, coeficientes = [], []
        for b in prep.bloques:
            for t in b.candidatas:
                if b.costos[regla][t]:
                    variables.append(x[b.indice, t])
                    coeficientes.append(b.costos[regla][t])
        terminos[regla] = suma(variables, coeficientes)

    # Ocupación por recurso y celda: quién empieza en la celda y quién viene de antes.
    def ocupacion(recurso_de) -> dict:
        tabla: dict = defaultdict(lambda: ([], [], 0, 0))
        for b in prep.bloques:
            recurso = recurso_de(b)
            for t in b.candidatas:
                for k in rejilla.cubre[t]:
                    inicios, previos, max_ini, max_prev = tabla[recurso, k]
                    if k == rejilla.inicio[t]:
                        inicios.append(x[b.indice, t])
                        max_ini += b.n
                    else:
                        previos.append(x[b.indice, t])
                        max_prev += b.n
                    tabla[recurso, k] = (inicios, previos, max_ini, max_prev)
        return tabla

    def no_solape(recurso_de, prefijo: str) -> Expr | None:
        """Estricto: como mucho una sesión por celda. Penalizado: pares exactos solapados."""
        pares = []
        for (recurso, k), (inicios, previos, max_ini, max_prev) in ocupacion(recurso_de).items():
            if max_ini + max_prev <= 1:
                continue
            if prep.estricto:
                modelo.add_at_most_one(inicios + previos)
            else:
                pares.append(
                    pares_solapados(modelo, inicios, previos, max_ini, max_prev, f"{prefijo}_{k}_{len(pares)}")
                )
        return None if prep.estricto else suma(pares)

    # R002: conflicto de docente.
    r002 = no_solape(lambda b: b.docente, "doc")
    terminos["R002"] = 0 if r002 is None else r002

    # Grupo: salón base / relajación (decisiones del modelo) o S001 (regla de negocio).
    solape_grupo: dict[str, cp_model.IntVar] = {}
    coste_solapes: list = []
    if modo_grupo == SALON_BASE or (reglas.conflicto_grupo and prep.estricto):
        for (_, _k), (inicios, previos, max_ini, max_prev) in ocupacion(lambda b: b.grupo).items():
            if max_ini + max_prev > 1:
                modelo.add(suma(inicios + previos) <= 1)
        if reglas.conflicto_grupo:
            terminos["S001"] = 0
    else:
        if reglas.conflicto_grupo:
            s001 = no_solape(lambda b: b.grupo, "grp")
            terminos["S001"] = 0 if s001 is None else s001
        if modo_grupo == RELAJADO:
            sesiones_grupo: dict[str, int] = defaultdict(int)
            for b in prep.bloques:
                sesiones_grupo[b.grupo] += b.n
            for (grupo, _k), (inicios, previos, max_ini, max_prev) in ocupacion(lambda b: b.grupo).items():
                if max_ini + max_prev <= 1:
                    continue
                if grupo not in solape_grupo:
                    solape_grupo[grupo] = modelo.new_bool_var(f"solape_{grupo}")
                    coste_solapes.append((solape_grupo[grupo], sesiones_grupo[grupo] - 1))
                modelo.add(
                    suma(inicios + previos) <= 1 + (max_ini + max_prev - 1) * solape_grupo[grupo]
                )

    # Carga por hora <= salones: condición necesaria y suficiente para R001 = 0
    # (las sesiones de un día forman un grafo de intervalos).
    exceso = []
    if limitar_carga:
        for (_, k), (inicios, previos, max_ini, max_prev) in ocupacion(lambda b: "*").items():
            if max_ini + max_prev <= n_salones:
                continue
            carga = suma(inicios + previos)
            if prep.estricto:
                modelo.add(carga <= n_salones)
            else:
                e = modelo.new_int_var(0, max_ini + max_prev - n_salones, f"exceso_{k}")
                modelo.add(e >= carga - n_salones)
                exceso.append(e)

    terminos["R006"] = _r006(modelo, prep, x)

    hard_terminos = [terminos[r] for r in terminos if reglas.nivel(r) == "hard"]
    hard_terminos.extend(exceso)  # aproximación de R001 en modo penalizado; la fase 2 da el exacto
    soft_terminos = [terminos[r] for r in terminos if reglas.nivel(r) == "soft"]
    if coste_solapes:  # cota inferior de R007, no su valor exacto (lo da la fase 2)
        soft_terminos.append(suma([v for v, _ in coste_solapes], [c for _, c in coste_solapes]))
    return ModeloTiempos(
        modelo,
        x,
        terminos,
        hard=_sumar(hard_terminos),
        soft=_sumar(soft_terminos),
        solape_grupo=solape_grupo,
    )


def _r006(modelo: cp_model.CpModel, prep: Preparacion, x: dict) -> Expr:
    """R006 por (nombre_materia, día): pares con duraciones que suman > 2.

    Con duraciones enteras >= 1 solo se libra el par 1 h + 1 h, así que el castigo
    es C(N, 2) − C(A, 2), con N sesiones de la materia ese día y A de ellas de 1 h.
    Agrupa por nombre sin distinguir grupo, igual que el código original (P004).
    """
    con_largas = {b.nombre_materia for b in prep.bloques if b.duracion != 1}
    todas: dict[tuple[str, str], tuple[list, list, int, int]] = {}
    for b in prep.bloques:
        if b.nombre_materia not in con_largas:
            continue
        por_dia: dict[str, list] = defaultdict(list)
        for t in b.candidatas:
            por_dia[prep.rejilla.dia(t)].append(x[b.indice, t])
        for dia, variables in por_dia.items():
            n_vars, a_vars, max_n, max_a = todas.get((b.nombre_materia, dia), ([], [], 0, 0))
            n_vars = n_vars + variables
            max_n += b.n
            if b.duracion == 1:
                a_vars = a_vars + variables
                max_a += b.n
            todas[b.nombre_materia, dia] = (n_vars, a_vars, max_n, max_a)

    terminos = []
    for i, (n_vars, a_vars, max_n, max_a) in enumerate(todas.values()):
        pares_todos = combinaciones_2(modelo, suma(n_vars), max_n, f"r006_n_{i}")
        pares_cortos = combinaciones_2(modelo, suma(a_vars), max_a, f"r006_a_{i}")
        terminos.append(pares_todos - pares_cortos)
    return suma(terminos) if terminos else 0


def _sumar(expresiones: list[Expr]) -> Expr:
    no_nulas = [e for e in expresiones if not (isinstance(e, int) and e == 0)]
    if not no_nulas:
        return 0
    total = no_nulas[0]
    for e in no_nulas[1:]:
        total = total + e
    return total


def extraer_franjas(prep: Preparacion, mt: ModeloTiempos, solver: cp_model.CpSolver) -> dict[int, int]:
    """sesión.id -> franja. Dentro de un bloque las sesiones son intercambiables."""
    asignacion: dict[int, int] = {}
    for b in prep.bloques:
        elegidas: list[int] = []
        for t in b.candidatas:
            elegidas.extend([t] * solver.value(mt.x[b.indice, t]))
        elegidas.sort(key=lambda t: (prep.rejilla.inicio[t], t))
        for sesion, t in zip(b.sesiones, elegidas, strict=True):
            asignacion[sesion.id] = t
    return asignacion


def bloques_por_docente(prep: Preparacion) -> dict[str, list[Bloque]]:
    resultado: dict[str, list[Bloque]] = defaultdict(list)
    for b in prep.bloques:
        resultado[b.docente].append(b)
    return resultado
