"""Opciones de negocio del solver con la semántica exacta de horario_cpsat.

- turno_duro          -> Reglas.turno_duro          (R003 pasa a hard)
- disponibilidad_dura -> Reglas.disponibilidad_dura (R005 pasa a hard)
- conflicto_grupo     -> Reglas.conflicto_grupo     (activa S001, siempre hard)
- modo_duras          -> OpcionesSolver.modo_duras  ("estricto" | "penalizado")
"""

from horario_cpsat.solver import ESTRICTO, PENALIZADO

from integrations.solver.exceptions import InvalidSolverOptions

HARD_OPTION_DEFAULTS = {
    "turno_duro": False,
    "disponibilidad_dura": False,
    "conflicto_grupo": False,
    "modo_duras": ESTRICTO,
}
MODOS_DURAS = (ESTRICTO, PENALIZADO)


def normalize_hard_options(raw: dict | None) -> dict:
    raw = dict(raw or {})
    unknown = set(raw) - set(HARD_OPTION_DEFAULTS)
    if unknown:
        raise InvalidSolverOptions(f"Opciones desconocidas: {', '.join(sorted(unknown))}")
    out = {**HARD_OPTION_DEFAULTS, **raw}
    for key in ("turno_duro", "disponibilidad_dura", "conflicto_grupo"):
        if not isinstance(out[key], bool):
            raise InvalidSolverOptions(f"'{key}' debe ser booleano.")
    if out["modo_duras"] not in MODOS_DURAS:
        raise InvalidSolverOptions(f"'modo_duras' debe ser uno de {MODOS_DURAS}.")
    return out


def normalize_soft_options(raw: dict | None) -> dict:
    """El solver no expone parámetros de reglas soft (todas pesan 1): se reserva vacío."""
    if raw:
        raise InvalidSolverOptions("El motor actual no admite opciones de restricciones soft.")
    return {}
