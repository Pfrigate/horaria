# Análisis del solver `horario_cpsat`

Revisado en el commit `b980c8c` del repositorio. El backend **no modifica** el paquete ni sus pruebas.

## 1. Estructura

| Módulo | Papel |
|---|---|
| `dominio.py` | Dataclasses `Docente`, `Salon`, `Materia`, `Timeslot`, `ClassSession`, `HardSoftScore`, `HorarioUniversidad`; constantes `DIAS_SEMANA`, `TURNOS`, `DURACIONES`; `split_sesiones`, `generar_timeslots`, `generar_sesiones`, `construir_problema` |
| `reglas.py` | `NOMBRES`, `REGLAS_BASE`, `SIEMPRE_DURAS`, dataclass `Reglas` |
| `evaluador.py` | Evaluador de referencia `evaluar()` → `Evaluacion(coincidencias, reglas, score)` |
| `preparacion.py`, `cota.py`, `modelo_tiempos.py`, `modelo_salones.py`, `cpsat_util.py` | Modelo CP-SAT por fases (internos) |
| `solver.py` | `OpcionesSolver`, `ResultadoSolver`, `resolver_horario`, `explicar_restricciones_incumplidas` |
| `datos.py`, `cli.py` | Cargador JSON y CLI (`python -m horario_cpsat`); el backend **no** los usa |

## 2. Contrato público usado por el backend

```python
construir_problema(materias: list[Materia], docentes: list[Docente], salones: list[Salon]) -> HorarioUniversidad
resolver_horario(problema, segundos=10, reglas: Reglas | None = None, opciones: OpcionesSolver | None = None) -> HorarioUniversidad
explicar_restricciones_incumplidas(solucion) -> list[tuple[str, str]]
```

`resolver_horario` devuelve una **copia** del problema con `sesiones[*].timeslot` y `sesiones[*].salon` asignados,
`score: HardSoftScore | None` y `resultado: ResultadoSolver`:

| Campo | Contenido |
|---|---|
| `estado` | `OPTIMO`, `FACTIBLE`, `INFACTIBLE`, `MEJOR_INFACTIBLE`, `SIN_SOLUCION` (strings, no enum) |
| `mensaje` | Texto explicativo |
| `cota_inferior_soft` | Cota inferior demostrada del soft |
| `fases` | `list[InfoFase(nombre, estado, hard, soft, cota_soft, segundos, notas)]` |
| `advertencias` | Discrepancias modelo/evaluador |
| `evaluacion.coincidencias` | Desglose por regla `{"R001": n, …, ["S001": n]}` |
| `segundos` | Tiempo total |

`score` es `None` cuando no hay horario (INFACTIBLE, SIN_SOLUCION).

## 3. Entidades y atributos consumidos

| Clase | Atributos | Notas |
|---|---|---|
| `Docente` | `nombre: str`, `disponibilidad: dict[str, list[{"inicio","fin"}]]` | Día ausente = no disponible; `{}` = nunca disponible. La franja debe caber en **un** bloque (no se fusionan). Horas `HH:MM` estrictas. |
| `Salon` | `edificio: str`, `numero_interior: str` | Identidad = igualdad de ambos campos; `codigo = edificio-numero_interior` |
| `Materia` | `nombre_materia`, `grupo`, `horas_por_semana`, `programa_educativo`, `bloque_hora`, `turno`, `docente_asignado` | Las relaciones son **strings** |

Preprocesamiento: `split_sesiones(horas, bloque)` genera sesiones de `bloque` horas y el resto en sesiones de 1 h
(5,2 → [2,2,1]); `bloque_hora < 1` lanza `ValueError`.

Franjas fijas (`generar_timeslots`): LUNES–VIERNES × {MATUTINO 07–14, VESPERTINO 14–21} × duraciones {1, 2} h,
130 franjas con `id` 1..130. **No son configurables.**

## 4. Reglas

Todas pesan 1. Solo es configurable el nivel (hard/soft) de algunas.

| Regla | Nombre | Nivel | Clave que usa |
|---|---|---|---|
| R001 | Conflicto de salón | hard | salón + día, solape |
| R002 | Conflicto de docente | hard | `docente_asignado` + día, solape |
| R003 | Sesión fuera de turno | soft · hard con `turno_duro` | `turno_materia` vs `timeslot.turno` |
| R004 | Duración de sesión inválida | hard | duración vs franja (dominio) |
| R005 | Docente no disponible | soft · hard con `disponibilidad_dura` | `Docente.disponibilidad` |
| R006 | Máximo 2 horas materia por día | soft | `nombre_materia` + día (**sin distinguir grupo**) |
| R007 | Grupo en múltiples salones | soft | `grupo` |
| R008 | Distribución de grupos por salón | soft | día + salón |
| R009 | Cambio de salón en sesiones consecutivas | soft | `grupo` + día |
| S001 | Conflicto de grupo | hard, solo con `conflicto_grupo` | `grupo` + día, solape |

## 5. Opciones de negocio

| Opción | Objeto | Efecto |
|---|---|---|
| turno duro | `Reglas(turno_duro=True)` | R003 → hard |
| disponibilidad dura | `Reglas(disponibilidad_dura=True)` | R005 → hard |
| conflicto de grupo | `Reglas(conflicto_grupo=True)` | añade S001 (hard) |
| modo de duras penalizadas | `OpcionesSolver(modo_duras="penalizado")` | devuelve el mejor horario aunque hard < 0 (`MEJOR_INFACTIBLE`) en lugar de `INFACTIBLE` |
| hilos / semilla | `OpcionesSolver(hilos, semilla)` | parámetros CP-SAT |

## 6. Lo que el motor **no** soporta

Salón fijo por asignación, capacidad o tipo de salón, máximo de horas por docente, franjas configurables por
institución, pesos de reglas soft, días sábado/domingo. El backend guarda esos datos, pero no los envía al motor.
El validador emite avisos cuando son relevantes.

## 7. Pruebas existentes (línea base)

`.venv\Scripts\python -m pytest -q` en la raíz: **67 passed, 1 failed, 2 skipped** (17 s).

- Falla `tests/test_solver.py::test_i03_un_docente_con_71_sesiones`. En modo penalizado obtiene `-98hard` donde
  la prueba espera `-1`. El fallo ya estaba antes del backend y depende del tiempo de cómputo. Lo hemos dejado
  tal cual porque no podemos modificar el motor ni sus pruebas.
- Se omiten `test_i06_datos_reales` (requiere la variable `HORARIOS_DATOS`) y otra prueba condicional.
