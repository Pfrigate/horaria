"""CLI: `python -m horario_cpsat --datos <dir con asignacion.json>`.

Equivalente a `python -m src.main` de Timefold: carga los JSON, resuelve, imprime
el score con su explicación por restricción y guarda el horario en JSON y CSV.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from .datos import cargar_datos_json
from .dominio import HorarioUniversidad, construir_problema
from .reglas import NOMBRES, Reglas
from .solver import ESTRICTO, PENALIZADO, OpcionesSolver, resolver_horario


def _argumentos(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="horario_cpsat", description=__doc__)
    p.add_argument("--datos", default="data", help="carpeta con asignacion.json y disponibilidad_docentes.json")
    p.add_argument("--salida", default="salida", help="carpeta donde se escriben horario.json y horario.csv")
    p.add_argument("--segundos", type=float, default=180, help="límite de tiempo total (por defecto 180)")
    p.add_argument("--hilos", type=int, default=8, help="workers de CP-SAT (por defecto 8)")
    p.add_argument("--semilla", type=int, default=0)
    p.add_argument(
        "--modo-duras",
        choices=[ESTRICTO, PENALIZADO],
        default=ESTRICTO,
        help="estricto: INFACTIBLE si no hay horario sin conflictos; penalizado: mejor horario infactible (P026)",
    )
    p.add_argument("--turno-duro", action="store_true", help="R003 como regla dura (P001)")
    p.add_argument("--disponibilidad-dura", action="store_true", help="R005 como regla dura (P002)")
    p.add_argument("--conflicto-grupo", action="store_true", help="añade S001: un grupo no puede tener dos sesiones a la vez")
    p.add_argument("--log", action="store_true", help="muestra el log de búsqueda de CP-SAT")
    return p.parse_args(argv)


def imprimir_resultado(solucion: HorarioUniversidad) -> None:
    r = solucion.resultado
    total = len(solucion.sesiones)
    asignadas = sum(1 for s in solucion.sesiones if s.timeslot is not None and s.salon is not None)
    print()
    for fase in r.fases:
        print(f"  {fase.resumen()}")
    print(f"\nEstado: {r.estado} — {r.mensaje}")
    print(f"Score final: {solucion.score if solucion.score else '(sin horario)'}")
    porcentaje = asignadas / total * 100 if total else 0
    print(f"Asignadas: {asignadas}/{total} ({porcentaje:.1f}%) | No asignadas: {total - asignadas}")
    if r.evaluacion is not None:
        print("\nRestricciones incumplidas (tipo -> penalizacion):")
        explicacion = r.evaluacion.explicar()
        for nombre, score in explicacion or [("Ninguna", "")]:
            print(f"  - {nombre}: {score}" if score else f"  - {nombre}")
    for advertencia in r.advertencias:
        print(f"ADVERTENCIA: {advertencia}")
    print(f"Tiempo total: {r.segundos:.1f} s")


def guardar_salida(solucion: HorarioUniversidad, carpeta: Path) -> tuple[Path, Path]:
    carpeta.mkdir(parents=True, exist_ok=True)
    filas = [
        {
            "id": s.id,
            "materia": s.nombre_materia,
            "grupo": s.grupo,
            "programa_educativo": s.programa_educativo,
            "docente": s.docente_asignado,
            "turno_materia": s.turno_materia,
            "duracion_horas": s.duracion_horas,
            "franja_id": s.timeslot.id if s.timeslot else None,
            "dia": s.timeslot.dia_semana if s.timeslot else None,
            "hora_inicio": s.timeslot.hora_inicio.strftime("%H:%M") if s.timeslot else None,
            "hora_fin": s.timeslot.hora_fin.strftime("%H:%M") if s.timeslot else None,
            "turno_franja": s.timeslot.turno if s.timeslot else None,
            "salon": s.salon.codigo if s.salon else None,
        }
        for s in solucion.sesiones
    ]
    r = solucion.resultado
    ruta_json = carpeta / "horario.json"
    ruta_json.write_text(
        json.dumps(
            {
                "estado": r.estado,
                "mensaje": r.mensaje,
                "score": str(solucion.score) if solucion.score else None,
                "cota_inferior_soft": r.cota_inferior_soft,
                "desglose": {
                    regla: {"nombre": NOMBRES[regla], "nivel": r.evaluacion.reglas.nivel(regla), "coincidencias": n}
                    for regla, n in r.evaluacion.coincidencias.items()
                }
                if r.evaluacion
                else {},
                "segundos": round(r.segundos, 2),
                "sesiones": filas,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    ruta_csv = carpeta / "horario.csv"
    with ruta_csv.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(filas[0]) if filas else ["id"])
        writer.writeheader()
        writer.writerows(filas)
    return ruta_json, ruta_csv


def main(argv: list[str] | None = None) -> int:
    args = _argumentos(argv)
    materias, docentes, salones = cargar_datos_json(args.datos)
    if not materias:
        print(f"No hay materias en {Path(args.datos) / 'asignacion.json'}.", file=sys.stderr)
        return 2
    problema = construir_problema(materias, docentes, salones)
    print(
        f"Materias: {len(materias)} | Sesiones: {len(problema.sesiones)} | "
        f"Grupos: {len({m.grupo for m in materias})} | "
        f"Docentes con carga: {len({m.docente_asignado for m in materias})} | Salones: {len(salones)}"
    )
    reglas = Reglas(
        turno_duro=args.turno_duro,
        disponibilidad_dura=args.disponibilidad_dura,
        conflicto_grupo=args.conflicto_grupo,
    )
    opciones = OpcionesSolver(
        modo_duras=args.modo_duras, hilos=args.hilos, semilla=args.semilla, log=args.log
    )
    solucion = resolver_horario(problema, segundos=args.segundos, reglas=reglas, opciones=opciones)
    imprimir_resultado(solucion)
    if solucion.score is not None:
        ruta_json, ruta_csv = guardar_salida(solucion, Path(args.salida))
        print(f"\nHorario guardado en {ruta_json} y {ruta_csv}")
    return 0 if solucion.resultado.estado in ("OPTIMO", "FACTIBLE") else 1
