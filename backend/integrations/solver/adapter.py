"""Punto de entrada único: validar -> mapear -> construir_problema -> resolver_horario -> parsear.

Respeta la firma pública del motor: resolver_horario(problema, segundos, reglas, opciones).
"""

from __future__ import annotations

import logging

from horario_cpsat import construir_problema, resolver_horario

from integrations.solver import mapper, result_parser, validator
from integrations.solver.dto import ProblemInput, SolverRunResult
from integrations.solver.exceptions import SolverExecutionError, SolverValidationError

logger = logging.getLogger("horaria.solver")


def run(problem: ProblemInput, *, solve=resolver_horario) -> SolverRunResult:
    report = validator.validate(problem)
    if not report.ok:
        raise SolverValidationError(report)
    mapped = mapper.to_solver(problem)
    problema = construir_problema(mapped.materias, mapped.docentes, mapped.salones)
    logger.info(
        "solver.start",
        extra={"sessions": len(problema.sesiones), "teachers": len(mapped.docentes), "rooms": len(mapped.salones)},
    )
    try:
        solucion = solve(problema, mapped.timeout_seconds, reglas=mapped.reglas, opciones=mapped.opciones)
    except Exception as exc:  # el motor es una caja negra: se encapsula cualquier fallo
        raise SolverExecutionError(f"{type(exc).__name__}: {exc}") from exc
    result = result_parser.parse(solucion, mapped)
    result.validation_warnings = [i.as_dict() for i in report.warnings]
    logger.info("solver.end", extra={"status": result.status, "score": result.score, "seconds": result.seconds})
    return result
