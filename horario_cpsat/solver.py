"""Orquestación del solver CP-SAT.

`resolver_horario(problema, segundos)` tiene la misma firma y el mismo tipo de
retorno que `solver_runner.resolver_horario` de Timefold, para poder sustituirlo
en `src/main.py` y en `backend/corridas/tasks.py`.

Flujo:
  0. Cota inferior del soft por docente (`cota.py`); también detecta infactibilidad.
  1. Franjas con un salón base por grupo (`modelo_tiempos.py`, modo "salon_base").
  2. Salones (`modelo_salones.py`): asignación directa si hay un salón por grupo;
     si no, modelo CP-SAT exacto.
  3. Solo en modo estricto, si queda brecha con la cota: franjas con la relajación
     que permite solapes de grupo (modo "relajado"). Su cota es global, así que
     sirve para demostrar el óptimo; si encuentra algo mejor, se completa con salones.
  4. Score del mejor horario con el evaluador de referencia, comparado regla a
     regla con los términos de los modelos.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace

from .cota import calcular_cota
from .cpsat_util import InfoFase, ParametrosCpSat, resolver_lexicografico
from .dominio import HardSoftScore, HorarioUniversidad
from .evaluador import Evaluacion, evaluar
from .modelo_salones import (
    construir_modelo_salones,
    grupos_sin_solape,
    hint_salones,
    salon_base_por_grupo,
)
from .modelo_tiempos import LIBRE, RELAJADO, SALON_BASE, construir_modelo_tiempos, extraer_franjas
from .preparacion import Preparacion, preparar
from .reglas import Reglas

ESTRICTO = "estricto"
PENALIZADO = "penalizado"

_ETIQUETAS = {
    SALON_BASE: "salón base por grupo",
    RELAJADO: "relajación con solapes de grupo",
    LIBRE: "sin salón base",
}


@dataclass
class OpcionesSolver:
    # P026: "estricto" devuelve INFACTIBLE si no hay horario con hard = 0;
    # "penalizado" devuelve el mejor horario infactible, como Timefold.
    modo_duras: str = ESTRICTO
    hilos: int = 8
    semilla: int = 0
    log: bool = False


@dataclass
class ResultadoSolver:
    """Estados: OPTIMO (factible y soft = cota inferior), FACTIBLE, INFACTIBLE
    (demostrado, sin horario), MEJOR_INFACTIBLE (modo penalizado, hard < 0) y
    SIN_SOLUCION (se agotó el tiempo)."""

    estado: str = "SIN_SOLUCION"
    mensaje: str = ""
    cota_inferior_soft: int | None = None
    fases: list[InfoFase] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    evaluacion: Evaluacion | None = None
    segundos: float = 0.0


@dataclass
class _Candidato:
    evaluacion: Evaluacion
    franja_de: dict[int, int]
    salon_de: dict[int, int]


def resolver_horario(
    problema: HorarioUniversidad,
    segundos: float = 10,
    reglas: Reglas | None = None,
    opciones: OpcionesSolver | None = None,
) -> HorarioUniversidad:
    reglas = reglas or Reglas()
    opciones = opciones or OpcionesSolver()
    if opciones.modo_duras not in (ESTRICTO, PENALIZADO):
        raise ValueError(f"modo_duras desconocido: {opciones.modo_duras!r}")
    estricto = opciones.modo_duras == ESTRICTO
    parametros = ParametrosCpSat(opciones.hilos, opciones.semilla, opciones.log)
    inicio = time.perf_counter()
    limite = inicio + segundos

    def restante() -> float:
        return max(0.0, limite - time.perf_counter())

    resultado = ResultadoSolver()
    sesiones = [replace(s, timeslot=None, salon=None) for s in problema.sesiones]
    solucion = HorarioUniversidad(
        timeslots=problema.timeslots,
        salones=problema.salones,
        docentes=problema.docentes,
        sesiones=sesiones,
        resultado=resultado,
    )

    def terminar(estado: str, mensaje: str) -> HorarioUniversidad:
        resultado.estado = estado
        resultado.mensaje = mensaje
        resultado.segundos = time.perf_counter() - inicio
        return solucion

    if not sesiones:
        solucion.score = HardSoftScore(0, 0)
        resultado.evaluacion = evaluar(sesiones, problema.docentes, reglas)
        return terminar("OPTIMO", "No hay sesiones que programar.")
    if not problema.salones:
        return terminar("INFACTIBLE", "No hay salones.")

    prep = preparar(solucion, reglas, estricto)
    if prep.sin_candidatas:
        ejemplos = "; ".join(b.describir() for b in prep.sin_candidatas[:5])
        return terminar(
            "INFACTIBLE",
            f"{len(prep.sin_candidatas)} bloque(s) de sesiones sin ninguna franja posible "
            f"(duración inexistente o reglas duras): {ejemplos}",
        )

    # Fase 0: cota inferior por docente.
    cota = calcular_cota(prep, segundos=min(0.1 * segundos, 20.0), parametros=parametros)
    info0 = InfoFase("Fase 0 cota inferior por docente", segundos=cota.segundos)
    resultado.fases.append(info0)
    if cota.valor is None:
        info0.estado = "INFEASIBLE"
        info0.notas.append(f"el docente «{cota.docente_infactible}» no cabe sin solaparse")
        if estricto:
            return terminar(
                "INFACTIBLE",
                f"El docente «{cota.docente_infactible}» no puede impartir todas sus sesiones "
                "sin solaparse en las franjas permitidas.",
            )
    else:
        info0.estado = "OPTIMAL" if cota.exacta else "FEASIBLE"
        info0.soft = cota.valor
    cota_global = cota.valor

    n_salones = len(problema.salones)
    hay_salon_por_grupo = n_salones >= len({s.grupo for s in sesiones})
    candidatos: list[_Candidato] = []

    def resolver_franjas(modo: str, fraccion: float, hint: dict | None = None):
        info = InfoFase(f"Fase 1 franjas ({_ETIQUETAS[modo]})")
        resultado.fases.append(info)
        mt = construir_modelo_tiempos(prep, n_salones=n_salones, modo_grupo=modo)
        for clave, valor in (hint or {}).items():
            mt.modelo.add_hint(mt.x[clave], valor)
        solver = resolver_lexicografico(
            mt.modelo,
            mt.hard,
            mt.soft,
            segundos=restante() * fraccion,
            parametros=parametros,
            info=info,
            cota_soft=cota_global if estricto else None,
        )
        return mt, solver, info

    def completar(mt, solver1, fraccion: float) -> None:
        franja_de = extraer_franjas(prep, mt, solver1)
        esperado = {r: _valor(solver1, e) for r, e in mt.terminos.items()}
        asignacion = _asignar_salones(
            prep, sesiones, franja_de, problema, estricto, restante() * fraccion, parametros, resultado
        )
        if asignacion is None:
            return
        salon_de, esperado_salones = asignacion
        esperado.update(esperado_salones)
        evaluacion = _aplicar(sesiones, problema, franja_de, salon_de, reglas)
        for regla, valor in sorted(esperado.items()):
            obtenido = evaluacion.coincidencias.get(regla)
            if obtenido is not None and obtenido != valor:
                resultado.advertencias.append(
                    f"{regla}: el modelo calcula {valor} y el evaluador {obtenido}"
                )
        candidatos.append(_Candidato(evaluacion, franja_de, salon_de))

    # Intento 1: un salón base por grupo.
    mt, solver1, info1 = resolver_franjas(SALON_BASE, 0.5 if hay_salon_por_grupo else 0.35)
    hint_relajado = None
    if solver1 is not None:
        hint_relajado = {clave: solver1.value(var) for clave, var in mt.x.items()}
        if reglas.conflicto_grupo and estricto and hay_salon_por_grupo and info1.estado == "OPTIMAL":
            # Con S001 duro el salón base no restringe nada: este óptimo es global.
            cota_global = max(cota_global or 0, info1.soft or 0)
        completar(mt, solver1, 0.5)

    # Intento 2: relajación (solo estricto: su cota es válida si R001 = 0).
    def mejor_soft() -> int | None:
        factibles = [-c.evaluacion.score.soft_score for c in candidatos if c.evaluacion.score.hard_score == 0]
        return min(factibles) if factibles else None

    if estricto and not reglas.conflicto_grupo:
        actual = mejor_soft()
        brecha = actual is None or cota_global is None or actual > cota_global
        if brecha and (restante() > 1.0 or actual is None):
            mt2, solver2, info2 = resolver_franjas(RELAJADO, 0.7 if actual is not None else 0.6, hint_relajado)
            if solver2 is not None:
                if info2.cota_soft is not None:
                    cota_global = max(cota_global or 0, info2.cota_soft)
                grupos_con_solape = sum(solver2.value(v) for v in mt2.solape_grupo.values())
                info2.notas.append(f"grupos con sesiones simultáneas: {grupos_con_solape}")
                if actual is None or (info2.soft is not None and info2.soft < actual):
                    completar(mt2, solver2, 1.0)
            elif info2.estado == "INFEASIBLE" and not candidatos:
                return terminar(
                    "INFACTIBLE",
                    "No existe asignación de franjas sin conflictos de docente y con salones "
                    "suficientes en cada hora.",
                )
    elif not estricto and solver1 is None and info1.estado == "INFEASIBLE":
        mt3, solver3, _ = resolver_franjas(LIBRE, 0.6)
        if solver3 is not None:
            completar(mt3, solver3, 1.0)

    resultado.cota_inferior_soft = cota_global
    if not candidatos:
        if info1.estado == "INFEASIBLE" and reglas.conflicto_grupo and estricto:
            return terminar("INFACTIBLE", "No existe horario sin conflictos de docente ni de grupo.")
        return terminar("SIN_SOLUCION", "Se agotó el tiempo antes de encontrar un horario.")

    mejor = max(candidatos, key=lambda c: c.evaluacion.score)
    evaluacion = _aplicar(sesiones, problema, mejor.franja_de, mejor.salon_de, reglas)
    solucion.score = evaluacion.score
    resultado.evaluacion = evaluacion

    soft = -evaluacion.score.soft_score
    if evaluacion.score.hard_score < 0:
        return terminar(
            "MEJOR_INFACTIBLE",
            f"Mejor horario encontrado con {-evaluacion.score.hard_score} penalización(es) dura(s).",
        )
    if cota_global is not None and soft <= cota_global:
        return terminar("OPTIMO", f"Óptimo global demostrado: soft = cota inferior ({cota_global}).")
    detalle = f"; cota inferior global {cota_global}" if cota_global is not None else ""
    return terminar("FACTIBLE", f"Horario factible con soft = -{soft}{detalle}.")


def _asignar_salones(
    prep: Preparacion,
    sesiones,
    franja_de: dict[int, int],
    problema: HorarioUniversidad,
    estricto: bool,
    segundos: float,
    parametros: ParametrosCpSat,
    resultado: ResultadoSolver,
) -> tuple[dict[int, int], dict[str, int]] | None:
    info = InfoFase("Fase 2 salones")
    resultado.fases.append(info)
    n_salones = len(problema.salones)
    if n_salones >= len({s.grupo for s in sesiones}) and grupos_sin_solape(sesiones, franja_de, prep.rejilla):
        info.estado, info.hard, info.soft = "OPTIMAL", 0, 0
        info.notas.append("un salón base distinto por grupo: R001, R007, R008 y R009 valen 0")
        return salon_base_por_grupo(sesiones, problema.salones), {
            "R001": 0,
            "R007": 0,
            "R008": 0,
            "R009": 0,
        }
    ms = construir_modelo_salones(sesiones, franja_de, n_salones, prep.rejilla, prep.reglas, estricto=estricto)
    hint_salones(ms, sesiones, franja_de, n_salones, prep.rejilla)
    solver = resolver_lexicografico(
        ms.modelo, ms.hard, ms.soft, segundos=max(5.0, segundos), parametros=parametros, info=info
    )
    if solver is None:
        return None
    salon_de = {
        s.id: next(r for r in range(n_salones) if solver.value(ms.y[i, r]))
        for i, s in enumerate(sesiones)
    }
    return salon_de, {r: _valor(solver, e) for r, e in ms.terminos.items()}


def _aplicar(sesiones, problema, franja_de, salon_de, reglas) -> Evaluacion:
    franjas = {ts.id: ts for ts in problema.timeslots}
    for s in sesiones:
        s.timeslot = franjas[franja_de[s.id]]
        s.salon = problema.salones[salon_de[s.id]]
    return evaluar(sesiones, problema.docentes, reglas)


def _valor(solver, expr) -> int:
    return expr if isinstance(expr, int) else int(solver.value(expr))


def explicar_restricciones_incumplidas(solucion: HorarioUniversidad) -> list[tuple[str, str]]:
    """Sustituto de la explicación de `SolutionManager` (R044)."""
    resultado = solucion.resultado
    if isinstance(resultado, ResultadoSolver) and resultado.evaluacion is not None:
        return resultado.evaluacion.explicar()
    return evaluar(solucion.sesiones, solucion.docentes).explicar()
