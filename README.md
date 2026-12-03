# horario_cpsat — motor de horarios con OR-Tools CP-SAT

Sustituto del motor Timefold descrito en [time.md](time.md). Reproduce sus reglas R001–R009 con la misma semántica y el mismo score `HardSoftScore` (`0hard/-88soft`), y expone las decisiones de negocio todavía abiertas como opciones.

## Uso

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt     # Windows (en Linux: .venv/bin/python)

# CLI: equivalente a `python -m src.main` de Timefold
.venv/Scripts/python -m horario_cpsat --datos "../Horarios (2)/Horarios/data" --segundos 180
```

Escribe `salida/horario.json` (estado, score, desglose por regla y sesiones) y `salida/horario.csv`.

| Opción | Efecto | Pregunta abierta |
|---|---|---|
| `--turno-duro` | R003 pasa al nivel hard | P001 |
| `--disponibilidad-dura` | R005 pasa al nivel hard | P002 |
| `--conflicto-grupo` | añade S001: un grupo no puede tener dos sesiones a la vez (hard) | P003 |
| `--modo-duras penalizado` | devuelve el mejor horario infactible, como Timefold, en lugar de `INFACTIBLE` | P026 |
| `--hilos`, `--semilla`, `--log` | parámetros de CP-SAT | P023 |

Sin opciones, el comportamiento es el del Timefold actual.

## Resultado con los datos reales (946 sesiones, 39 grupos, 44 docentes, 68 salones)

| Variante | Score | Estado | Tiempo |
|---|---|---|---|
| Reglas actuales | `0hard/-88soft` (44 fuera de turno + 44 no disponible) | **óptimo global demostrado** | ~8 s |
| `--turno-duro` | `0hard/-88soft` (todo en disponibilidad) | óptimo demostrado | ~4 s |
| `--conflicto-grupo` | `0hard/-88soft` | óptimo demostrado | ~6 s |
| `--disponibilidad-dura` | — | infactible: «lopez barrios isai» no cabe en sus franjas | <1 s |

Referencia histórica de Timefold: `0hard/-365soft` (time.md §4.8; no reproducible). La cota de 78 de §4.8 era correcta pero no alcanzable: el óptimo real es 88.

## Diseño

El problema se resuelve en fases. Cada una es exacta para las reglas que modela, y una relajación certifica el óptimo global.

1. **Cota inferior por docente** ([cota.py](horario_cpsat/cota.py)). Con cada docente por separado, se minimiza R003 + R005 sin solapar sus sesiones. Esto da una cota válida para cualquier horario factible y detecta docentes que no caben (infactibilidad con nombre).
2. **Franjas** ([modelo_tiempos.py](horario_cpsat/modelo_tiempos.py)). `x[bloque, franja]` cuenta cuántas sesiones idénticas empiezan en cada franja; la agregación elimina la simetría entre sesiones intercambiables. Términos exactos: R002, R003, R004 (como dominio), R005 y R006. Además se impone que la carga por hora no supere el número de salones, condición necesaria y suficiente para R001 = 0. Primero se resuelve con **un salón base por grupo**, sin solapes de grupo.
3. **Salones** ([modelo_salones.py](horario_cpsat/modelo_salones.py)). Si hay al menos un salón por grupo, un salón propio por grupo deja R001, R007, R008 y R009 en 0, que es el óptimo. Si no, un modelo CP-SAT con las fórmulas exactas de §9.2 (`C(n,2)` mediante tablas, pares consecutivos conocidos).
4. **Relajación certificadora**. Se permiten solapes de grupo pagando `n_g − 1`, el mínimo que cuesta R007 si un grupo usa dos salones. Es una relajación válida del problema completo, así que su cota es global: si coincide con el horario obtenido, el óptimo queda demostrado (estado `OPTIMO`). Si encuentra un horario mejor, se completa con salones y se conserva el mejor.
5. **Score** con el evaluador de referencia ([evaluador.py](horario_cpsat/evaluador.py)). Recorre pares con los mismos joins y filtros que las Constraint Streams y se compara regla a regla con los términos de los modelos. Una discrepancia aparece como `ADVERTENCIA`.

El modo penalizado resuelve cada fase de forma lexicográfica: primero minimiza hard y luego soft, con hard fijado. Los pares en conflicto se cuentan de forma exacta con `C(inicios, 2) + inicios · previos` por celda. No hay pesos `W` que mezclen niveles.

Estados (`solucion.resultado.estado`): `OPTIMO`, `FACTIBLE` (con cota), `INFACTIBLE` (demostrado, sin horario), `MEJOR_INFACTIBLE` (modo penalizado) y `SIN_SOLUCION` (sin tiempo).

## Integración

`horario_cpsat` mantiene los nombres de clases y campos de `src/models.py` y la firma `resolver_horario(problema, segundos)` de `src/solver_runner.py`. Para cambiar de motor basta con cambiar los imports:

```python
from horario_cpsat import Docente, Materia, Salon, construir_problema, resolver_horario
from horario_cpsat import explicar_restricciones_incumplidas  # sustituye a SolutionManager.explain
```

La solución tiene `sesiones[*].timeslot`, `sesiones[*].salon` y `score` (`str(score)` → `"0hard/-88soft"`). Además, `solucion.resultado` contiene el estado de CP-SAT, la cota inferior y el desglose por regla, de modo que la tarea Celery ya puede dejar de marcar como `lista` una corrida infactible (R041/S008). No necesita JVM.

Fuera de alcance, porque siguen en la aplicación: la carga desde Postgres de la ruta SaaS (R030–R038), los PDF (R046) y la persistencia (R042–R043). [datos.py](horario_cpsat/datos.py) replica solo el preprocesamiento de la CLI (R020–R029). Única diferencia deliberada: `bloque_hora = 0` lanza `ValueError` en lugar de colgar el proceso (R013).

## Pruebas

```bash
.venv/Scripts/python -m pytest -q          # 70 pruebas, ~20 s
```

- `test_evaluador.py`: T01–T14 de §10.2.
- `test_preproceso.py`: P-T01–P-T08 de §10.3.
- `test_equivalencia_modelo.py`: para 25 asignaciones aleatorias (con choques, duraciones de 3 h, nombres de materia repetidos y docentes duplicados), cada término del modelo CP-SAT coincide con el evaluador regla a regla (R001–R009 y S001).
- `test_solver.py`: I-01–I-06 de §10.4 en los dos modos, las opciones de dureza y los datos reales. Los datos se buscan en `../Horarios (2)/Horarios/data` o en la variable `HORARIOS_DATOS`.

Falta validar el evaluador contra `SolutionManager.explain` de Timefold con las mismas asignaciones (§10.6, paso 1). Requiere la JVM del repositorio original.
