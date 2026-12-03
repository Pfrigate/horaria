"""Carga de datos de la ruta CLI (`cargar_datos_json` de `src/main.py`, R020–R029).

Se conserva el preprocesamiento original para que CP-SAT reciba exactamente los
mismos datos que recibía Timefold: cualquier cambio aquí cambia el score.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from .dominio import DIAS_SEMANA, Docente, Materia, Salon


def normalizar_hora(valor) -> str | None:
    """R024: `HH:MM` o `HH:MM:SS` → `HH:MM`; `N/A` o formato inválido → None."""
    texto = str(valor).strip()
    if not texto or texto.upper() == "N/A":
        return None
    match = re.match(r"^(\d{2}:\d{2})(?::\d{2})?$", texto)
    return match.group(1) if match else None


def normalizar_texto(valor) -> str:
    """R021: identidad del docente sin acentos, en minúsculas y con espacios colapsados."""
    texto = "" if valor is None else str(valor)
    texto = "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", texto.lower().strip())


def normalizar_turno(valor) -> str:
    """R022: cualquier valor con «M» es MATUTINO; el resto (también nulo) VESPERTINO."""
    return "MATUTINO" if "M" in str(valor).upper() else "VESPERTINO"


def normalizar_dia(dia: str) -> str:
    dia_upper = dia.upper().replace("MIERCOLES", "MIÉRCOLES").replace("SABADO", "SÁBADO")
    if "MIÉRCOLES" in dia_upper or "MIERCOLES" in dia_upper:
        return "MIERCOLES"
    if "SÁBADO" in dia_upper or "SABADO" in dia_upper:
        return "SABADO"
    return dia_upper


def generar_salones() -> list[Salon]:
    """R026: catálogo fijo de 68 salones de la CLI."""
    salones = [Salon("A", str(n)) for n in range(101, 121)]
    salones += [Salon("B", str(n)) for n in range(201, 221)]
    salones += [Salon("C", str(n)) for n in range(301, 321)]
    salones += [Salon("Lab", str(n)) for n in range(1, 9)]
    return salones


def disponibilidad_por_turnos(turnos: set[str]) -> dict[str, list[dict[str, str]]]:
    """R025: disponibilidad por defecto. El vespertino empieza a las 13:00 (P017)."""
    turnos_normalizados = {t.upper() for t in turnos if t} or {"MATUTINO", "VESPERTINO"}
    disponibilidad: dict[str, list[dict[str, str]]] = {}
    for dia in DIAS_SEMANA:
        bloques = []
        if "MATUTINO" in turnos_normalizados:
            bloques.append({"inicio": "07:00", "fin": "14:00"})
        if "VESPERTINO" in turnos_normalizados:
            bloques.append({"inicio": "13:00", "fin": "21:00"})
        disponibilidad[dia] = bloques
    return disponibilidad


def cargar_datos_json(
    directorio: str | Path = "data", verbose: bool = True
) -> tuple[list[Materia], list[Docente], list[Salon]]:
    directorio = Path(directorio)
    ruta_asignacion = directorio / "asignacion.json"
    materias_data = []
    if ruta_asignacion.exists():
        materias_data = json.loads(ruta_asignacion.read_text(encoding="utf-8"))

    materias: list[Materia] = []
    turnos_por_docente: dict[str, set[str]] = {}
    for item in materias_data:
        try:
            horas = int(item.get("HS", 0))
        except (ValueError, TypeError):
            horas = 0
        nombre_docente = normalizar_texto(item.get("Nombre", ""))
        if horas == 0 or not nombre_docente:  # R020
            continue
        turno = normalizar_turno(item.get("TURNO", "M"))
        turnos_por_docente.setdefault(nombre_docente, set()).add(turno)
        materias.append(
            Materia(
                nombre_materia=str(item.get("ASIGNATURA", "Desconocida")),
                grupo=str(item.get("GRUPO", "Sin-Grupo")),
                horas_por_semana=horas,
                programa_educativo=str(item.get("PROG. EDUC", "Otros")),  # R029: None → "None"
                bloque_hora=1,  # R023
                turno=turno,
                docente_asignado=nombre_docente,
            )
        )

    ruta_dispo = directorio / "disponibilidad_docentes.json"
    dispo_data = {}
    if ruta_dispo.exists():
        dispo_data = json.loads(ruta_dispo.read_text(encoding="utf-8"))

    disponibilidad: dict[str, dict[str, list[dict[str, str]]]] = {}
    for nombre, dias in dispo_data.items():
        nombre_normalizado = normalizar_texto(nombre)
        if not nombre_normalizado:
            continue
        transformada = disponibilidad.setdefault(nombre_normalizado, {})
        for dia, horarios in dias.items():
            bloques = []
            for bloque in horarios:
                if len(bloque) >= 2:
                    inicio, fin = normalizar_hora(bloque[0]), normalizar_hora(bloque[1])
                    if inicio and fin:
                        bloques.append({"inicio": inicio, "fin": fin})
            if bloques:
                transformada.setdefault(normalizar_dia(dia), []).extend(bloques)

    con_defecto = []
    for nombre in turnos_por_docente:
        if not disponibilidad.get(nombre):
            disponibilidad[nombre] = disponibilidad_por_turnos(turnos_por_docente[nombre])
            con_defecto.append(nombre)

    if verbose:
        sin_carga = set(disponibilidad) - set(turnos_por_docente)
        print(
            f"Validación docentes -> con carga: {len(turnos_por_docente)}, "
            f"con disponibilidad: {len(disponibilidad)}, "
            f"con disponibilidad por defecto: {len(con_defecto)}, sin carga: {len(sin_carga)}"
        )

    docentes = [Docente(nombre, disponibilidad[nombre]) for nombre in sorted(disponibilidad)]
    return materias, docentes, generar_salones()
