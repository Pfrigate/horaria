# Matriz de correspondencia Django ↔ `horario_cpsat`

Implementación: [`integrations/solver/mapper.py`](../integrations/solver/mapper.py).
Verificación: [`tests/test_solver_integration.py`](../tests/test_solver_integration.py).

## Claves

El motor relaciona entidades por strings. Usamos los **UUID** de Django como claves opacas. Así dos docentes
homónimos no se fusionan en R002, y dos materias con el mismo nombre no se fusionan en R006. El mapa inverso
reconstruye el horario con referencias a las entidades originales.

## Materia ← `TeachingAssignment` (+ `Subject`, `AcademicGroup`)

| Atributo del motor | Origen Django | Validación previa |
|---|---|---|
| `nombre_materia` | `str(subject.id)` | — |
| `grupo` | `str(academic_group.id)` | — |
| `horas_por_semana` | `teaching_assignment.required_hours` (por defecto `subject.hours_per_week`) | ≥ 1 |
| `programa_educativo` | `academic_group.educational_program` *(campo añadido)* | — |
| `bloque_hora` | `subject.session_duration` | ∈ `DURACIONES` (1, 2) |
| `turno` | `academic_group.shift` *(campo añadido)* | ∈ `TURNOS` |
| `docente_asignado` | `str(teaching_assignment.teacher_id)` | el docente existe y está activo |

Solo entran las asignaciones activas del periodo cuya materia y cuyo grupo estén activos.

## Docente ← `Teacher` + `TeacherAvailability`

| Atributo del motor | Origen Django |
|---|---|
| `nombre` | `str(teacher.id)` |
| `disponibilidad` | Filas activas de `TeacherAvailability` por día. Los bloques `AVAILABLE` contiguos o solapados se fusionan y luego se restan los `UNAVAILABLE`. El formato es `{"LUNES": [{"inicio": "HH:MM", "fin": "HH:MM"}]}` |

Días: `MONDAY→LUNES`, `TUESDAY→MARTES`, `WEDNESDAY→MIERCOLES`, `THURSDAY→JUEVES`, `FRIDAY→VIERNES`, tomados de
`DIAS_SEMANA` del propio motor. El sábado y el domingo se ignoran con aviso. Un docente sin disponibilidad se envía
como `{}`, es decir, nunca disponible, igual que en el motor, y genera el aviso `TEACHER_WITHOUT_AVAILABILITY`.

## Salon ← `Classroom`

| Atributo del motor | Origen Django |
|---|---|
| `edificio` | `classroom.building` *(campo añadido)* |
| `numero_interior` | `classroom.code` |

`(institution, building, code)` es único.

## Reglas / OpcionesSolver ← `SchedulingConfiguration`

| Motor | Django |
|---|---|
| `Reglas.turno_duro` | `hard_constraints_options["turno_duro"]` |
| `Reglas.disponibilidad_dura` | `hard_constraints_options["disponibilidad_dura"]` |
| `Reglas.conflicto_grupo` | `hard_constraints_options["conflicto_grupo"]` |
| `OpcionesSolver.modo_duras` | `hard_constraints_options["modo_duras"]` (`estricto` \| `penalizado`) |
| `OpcionesSolver.hilos` | `solver_threads` |
| `OpcionesSolver.semilla` | `random_seed` |
| `segundos` (argumento) | `solver_timeout_seconds` |
| — | `soft_constraints_options`: reservado y validado como `{}`. El motor no tiene parámetros soft |

## Resultado → `ScheduleGeneration` / `Schedule` / `ScheduleSession`

| Motor | Django |
|---|---|
| `resultado.estado` | `ScheduleGeneration.solver_status` (sin traducir) |
| `str(score)` | `ScheduleGeneration.score`, `Schedule.score` |
| `evaluacion.coincidencias` + `Reglas.nivel()` + `NOMBRES` | `solver_metadata.breakdown` (formato `desglose` de la CLI) |
| suma de coincidencias hard | `ScheduleGeneration.conflict_count` |
| `cota_inferior_soft`, `fases`, `advertencias`, `mensaje` | `solver_metadata` |
| `explicar_restricciones_incumplidas()` | `solver_metadata.explanation` |
| sesión `(nombre_materia, grupo, docente_asignado)` | `ScheduleSession.teaching_assignment/subject/academic_group/teacher` |
| sesión `salon (edificio, numero_interior)` | `ScheduleSession.classroom` |
| `timeslot.dia_semana / hora_inicio / hora_fin / id / turno` | `weekday / start_time / end_time / solver_timeslot_id / shift` |
| `duracion_horas` | `ScheduleSession.duration` |

## Campos Django sin equivalente en el motor

Se guardan, pero el motor no los usa:
- `Teacher.max_hours_per_day/week`: aviso si se excede.
- `Classroom.capacity/classroom_type`.
- `AcademicGroup.student_count`.
- `TeachingAssignment.classroom`: aviso, porque no existe salón fijo en el motor.
- `TimeSlot`: aviso si hay franjas del motor fuera de las institucionales.
- `Subject.sessions_per_week`: informativo.
