"""Fase 2: asignación de salones con las franjas ya fijadas.

Con las horas fijas, R001, R007, R008 y R009 tienen formulaciones compactas y
exactas (time.md §9.2):

- R007 = Σ_g C(n_g, 2) − Σ_{g,r} C(c[g,r], 2), con c[g,r] sesiones del grupo en el salón.
- R008 = Σ_{d,r} (S² − Σ_g c[d,r,g]²) / 2, con c[d,r,g] sesiones del grupo ese día en el salón.
- R009 = pares consecutivos conocidos que no comparten salón.
- R001: estricto, como mucho una sesión por salón y hora; penalizado, pares exactos.

Si hay al menos un salón por grupo y ningún grupo solapa sus sesiones, un salón
base por grupo deja las cuatro reglas en 0, que es el óptimo: no hace falta CP-SAT.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations

from ortools.sat.python import cp_model

from .cpsat_util import Expr, combinaciones_2, pares_solapados, suma
from .dominio import ClassSession, Salon
from .preparacion import Rejilla
from .reglas import Reglas, son_consecutivas


@dataclass
class ModeloSalones:
    modelo: cp_model.CpModel
    y: dict[tuple[int, int], cp_model.IntVar]  # (posición de la sesión, salón) -> bool
    terminos: dict[str, Expr]
    hard: Expr
    soft: Expr


def grupos_sin_solape(sesiones: list[ClassSession], franja_de: dict[int, int], rejilla: Rejilla) -> bool:
    ocupadas: set[tuple[str, int]] = set()
    for s in sesiones:
        for k in rejilla.cubre[franja_de[s.id]]:
            if (s.grupo, k) in ocupadas:
                return False
            ocupadas.add((s.grupo, k))
    return True


def salon_base_por_grupo(sesiones: list[ClassSession], salones: list[Salon]) -> dict[int, int]:
    """sesión.id -> índice de salón: cada grupo (en orden alfabético) a un salón distinto."""
    grupos = sorted({s.grupo for s in sesiones})
    salon_de_grupo = {g: i for i, g in enumerate(grupos)}
    return {s.id: salon_de_grupo[s.grupo] % len(salones) for s in sesiones}


def construir_modelo_salones(
    sesiones: list[ClassSession],
    franja_de: dict[int, int],
    n_salones: int,
    rejilla: Rejilla,
    reglas: Reglas,
    *,
    estricto: bool,
) -> ModeloSalones:
    modelo = cp_model.CpModel()
    salones = range(n_salones)
    y = {
        (i, r): modelo.new_bool_var(f"y_{i}_{r}") for i in range(len(sesiones)) for r in salones
    }
    for i in range(len(sesiones)):
        modelo.add_exactly_one(y[i, r] for r in salones)  # R014

    terminos: dict[str, Expr] = {}

    # R001: por celda, quién empieza en ella y quién la cubre desde antes.
    inicios_en: dict[int, list[int]] = defaultdict(list)
    previos_en: dict[int, list[int]] = defaultdict(list)
    for i, s in enumerate(sesiones):
        t = franja_de[s.id]
        for k in rejilla.cubre[t]:
            (inicios_en if k == rejilla.inicio[t] else previos_en)[k].append(i)
    pares_r001 = []
    for k in set(inicios_en) | set(previos_en):
        ini, prev = inicios_en[k], previos_en[k]
        if len(ini) + len(prev) <= 1:
            continue
        for r in salones:
            if estricto:
                modelo.add_at_most_one([y[i, r] for i in ini + prev])
            else:
                pares_r001.append(
                    pares_solapados(
                        modelo,
                        [y[i, r] for i in ini],
                        [y[i, r] for i in prev],
                        len(ini),
                        len(prev),
                        f"r001_{k}_{r}",
                    )
                )
    terminos["R001"] = suma(pares_r001) if pares_r001 else 0

    # R007: concentrar cada grupo en un salón.
    por_grupo: dict[str, list[int]] = defaultdict(list)
    for i, s in enumerate(sesiones):
        por_grupo[s.grupo].append(i)
    pares_mismo_salon = []
    pares_totales = 0
    for g, (grupo, miembros) in enumerate(sorted(por_grupo.items())):
        n = len(miembros)
        pares_totales += n * (n - 1) // 2
        for r in salones:
            pares_mismo_salon.append(
                combinaciones_2(modelo, suma([y[i, r] for i in miembros]), n, f"r007_{g}_{r}")
            )
    terminos["R007"] = pares_totales - suma([p for p in pares_mismo_salon if not isinstance(p, int)])

    # R008: pares de grupos distintos en el mismo salón y día, a cualquier hora.
    por_dia_grupo: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for i, s in enumerate(sesiones):
        por_dia_grupo[rejilla.dia(franja_de[s.id])][s.grupo].append(i)
    r008 = []
    for d, (dia, grupos) in enumerate(sorted(por_dia_grupo.items())):
        if len(grupos) < 2:
            continue
        n_dia = sum(len(m) for m in grupos.values())
        for r in salones:
            # Σ_{g<h} c_g·c_h = C(S, 2) − Σ_g C(c_g, 2)
            todos = combinaciones_2(
                modelo, suma([y[i, r] for m in grupos.values() for i in m]), n_dia, f"r008_{d}_{r}"
            )
            dentro = [
                combinaciones_2(modelo, suma([y[i, r] for i in m]), len(m), f"r008_{d}_{r}_{j}")
                for j, m in enumerate(grupos.values())
            ]
            r008.append(todos - suma([c for c in dentro if not isinstance(c, int)]))
    terminos["R008"] = suma(r008) if r008 else 0

    # R009: pares consecutivos del mismo grupo y día que cambian de salón.
    mismos = []
    for miembros in por_grupo.values():
        for a, b in combinations(miembros, 2):
            ta = rejilla.franjas[franja_de[sesiones[a].id]]
            tb = rejilla.franjas[franja_de[sesiones[b].id]]
            if ta.dia_semana != tb.dia_semana or not son_consecutivas(ta, tb):
                continue
            # mismo ⇒ (y[a,r] ⇒ y[b,r]) para todo r; con un salón por sesión, misma sala.
            mismo = modelo.new_bool_var(f"mismo_{a}_{b}")
            for r in salones:
                modelo.add_bool_or([~mismo, ~y[a, r], y[b, r]])
            mismos.append(mismo)
    terminos["R009"] = len(mismos) - suma(mismos) if mismos else 0

    hard = suma([terminos[r] for r in terminos if reglas.nivel(r) == "hard"])
    soft = suma([terminos[r] for r in terminos if reglas.nivel(r) == "soft"])
    return ModeloSalones(modelo, y, terminos, hard=hard, soft=soft)


def hint_salones(
    ms: ModeloSalones,
    sesiones: list[ClassSession],
    franja_de: dict[int, int],
    n_salones: int,
    rejilla: Rejilla,
) -> None:
    """Hint voraz: salón base del grupo si está libre; si no, el primero libre.

    Recorrer las sesiones por hora de inicio y tomar cualquier salón libre es el
    algoritmo de partición de intervalos, así que si la carga por hora no supera
    el número de salones el hint ya cumple R001.
    """
    base = {g: i % n_salones for i, g in enumerate(sorted({s.grupo for s in sesiones}))}
    ocupado: set[tuple[int, int]] = set()
    orden = sorted(range(len(sesiones)), key=lambda i: rejilla.inicio[franja_de[sesiones[i].id]])
    elegido: dict[int, int] = {}
    for i in orden:
        celdas = rejilla.cubre[franja_de[sesiones[i].id]]
        preferidos = [base[sesiones[i].grupo]] + [r for r in range(n_salones)]
        r = next(
            (r for r in preferidos if all((r, k) not in ocupado for k in celdas)),
            base[sesiones[i].grupo],
        )
        elegido[i] = r
        ocupado.update((r, k) for k in celdas)
    for (i, r), var in ms.y.items():
        ms.modelo.add_hint(var, int(elegido[i] == r))
