"""Registro de recursos limitados por licencia.

Cada app de dominio registra su contador en AppConfig.ready(); así el licenciamiento no
importa modelos académicos ni de horarios (desacoplamiento).
"""

from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class LimitedResource:
    name: str
    plan_field: str  # campo de LicensePlan con el límite (None en el plan = ilimitado)
    label: str  # texto para mensajes: "docentes", "usuarios"...
    counter: Callable  # counter(institution) -> int, solo registros activos
    override_field: str | None = None  # campo de InstitutionLicense que sobrescribe el límite


_RESOURCES: dict[str, LimitedResource] = {}

FEATURES = {
    "schedule_generation": ("allow_schedule_generation", "generación de horarios"),
    "exports": ("allow_exports", "exportación de resultados"),
    "advanced_constraints": ("allow_advanced_constraints", "restricciones avanzadas"),
}


def register_resource(name, *, plan_field, label, counter, override_field=None):
    _RESOURCES[name] = LimitedResource(name, plan_field, label, counter, override_field)


def get_resource(name) -> LimitedResource:
    return _RESOURCES[name]


def all_resources() -> dict[str, LimitedResource]:
    return dict(_RESOURCES)
