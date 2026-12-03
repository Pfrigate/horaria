# Especificación de reglas del motor de horarios (Timefold)

> Documento de auditoría funcional y técnica del motor de optimización actual, preparado como base para migrarlo a Google OR-Tools CP-SAT.
>
> - **Fecha del análisis:** 2026-10-23
> - **Rama / commit analizado:** `feature/django-celery-scaffold` @ `51e33cc`
> - **Alcance:** todo el repositorio (`src/`, `backend/`, `frontend/`, `data/`, configuración Docker y dependencias). No se modificó código ni configuración.
> - **Ejecución:** no se ejecutó Timefold durante esta auditoría. Ningún score de este documento procede de una ejecución nueva; los que se citan como históricos proceden de artefactos ya presentes en el repositorio y se indica su origen.

## 0. Convenciones

### 0.1 Nivel de certeza

| Etiqueta | Significado |
|---|---|
| **Confirmado** | Leído literalmente en el código del repositorio (o en el código del paquete Timefold instalado en `.venv`). |
| **Inferido** | Deducido del código combinado con la documentación/código del framework, o calculado sobre los datos del repositorio con un script que replica la lógica del proyecto. No verificado por ejecución del solver. |
| **PENDIENTE DE CONFIRMACIÓN** | No se puede determinar con el código: requiere una decisión de negocio, una ejecución instrumentada o información externa. También se usa para toda sugerencia de regla o corrección. |

### 0.2 Tipo semántico de cada regla

| Tipo | Significado |
|---|---|
| **PROHIBICIÓN ESTRUCTURAL** | La asignación no se puede representar: no existe en el rango de valores ni en el modelo. Timefold nunca la evalúa. |
| **PENALIZACIÓN DURA** | La asignación se puede representar y el solver la explora, pero resta en el nivel *hard*. La solución devuelta puede violarla (queda infactible). |
| **PREFERENCIA BLANDA** | Resta en el nivel *soft*. Solo cambia la calidad del horario. |
| **VALIDACIÓN PRE-SOLVER / POST-SOLVER** | Lógica fuera de Timefold que aborta, filtra o transforma datos antes o después de resolver. |
| **DEPENDIENTE DE DATOS** | El efecto de la regla cambia según los datos cargados (BD, JSON, Excel). |

### 0.3 Identificadores

| Rango | Contenido |
|---|---|
| R001–R009 | Restricciones del `ConstraintProvider` (`define_constraints`), en el mismo orden en que se registran. |
| R010–R017 | Reglas estructurales implícitas en el modelo de dominio y en la generación de rangos de valores. |
| R020–R029 | Preprocesamiento de la ruta CLI (`src/main.py`). |
| R030–R038 | Preprocesamiento y validaciones de la ruta SaaS (`backend/`). |
| R040–R046 | Post-procesamiento y comportamientos posteriores al solver. |
| S001–S009 | Reglas **no implementadas** que el código o la documentación sugieren. Todas son PENDIENTE DE CONFIRMACIÓN. |
| P001–P028 | Preguntas abiertas de negocio o técnicas. |

Las rutas se dan relativas a la raíz del repositorio. Los números de línea corresponden al commit `51e33cc`.

---

## 1. Resumen ejecutivo

### 1.1 Problema que resuelve

El sistema genera el **horario semanal de clases** de una institución educativa (programas TSU/Ingeniería en los datos de ejemplo). La carga académica ya está decidida antes de llamar al solver: cada fila `Materia` dice qué asignatura cursa qué grupo, con qué docente, cuántas horas por semana, en qué turno y con qué tamaño de bloque. Cada materia se divide en **sesiones** de 1 o 2 horas. Para cada sesión, el solver decide **solo dos cosas**:

1. **En qué franja horaria** (`Timeslot`: día de lunes a viernes, hora de inicio, duración y turno).
2. **En qué salón** (`Salon`).

El solver **no** asigna docentes, **no** cambia grupos, **no** decide cuántas sesiones hay ni cuánto dura cada una, y **no** puede dejar sesiones sin asignar.

### 1.2 Entidades que intervienen

| Entidad | Rol en Timefold |
|---|---|
| `HorarioUniversidad` | `@planning_solution`: contiene los hechos, las entidades y el score. |
| `ClassSession` | `@planning_entity`: una sesión de clase con dos variables de planificación (`timeslot`, `salon`). |
| `Timeslot` | Hecho del problema y rango de valores de `ClassSession.timeslot`. Lo genera el código (130 franjas fijas). |
| `Salon` | Hecho del problema y rango de valores de `ClassSession.salon`. |
| `Docente` | Hecho del problema que lleva la disponibilidad horaria. Se une a la sesión **por nombre**. |
| `Materia` | DTO de entrada. No forma parte de la solución: `generar_sesiones()` la convierte en N `ClassSession`. |

### 1.3 Construcción, ejecución y retorno de una solución

Hay **dos rutas de ejecución** que comparten **la misma lógica de solver**. Las copias de `backend/solver/` son idénticas a `src/` salvo imports y docstrings; se verificó con `diff --strip-trailing-cr`.

- **Ruta A, CLI** (`python -m src.main`): `main()` → `cargar_datos_json()` lee `data/asignacion.json` y `data/disponibilidad_docentes.json` → `construir_problema()` → `resolver_horario(problema, segundos=180)` → `imprimir_resultado()` (score, explicación por restricción y PDFs en `outputs/`).
- **Ruta B, SaaS** (Django + Celery): `POST /api/corridas/` → `CorridaHorarioViewSet.perform_create()` encola `resolver_horario_task` en la cola Celery `solver` → la tarea lee Postgres (`academico`, `tenants`) → `construir_problema()` → `resolver_horario(problema, segundos=settings.SOLVER_SEGUNDOS)` (180 por defecto) → guarda `SesionAsignada` y los PDF (`ArchivoGenerado`) → la corrida queda en `lista` o `error`.

### 1.4 Dónde viven las reglas de negocio

| Componente | Reglas |
|---|---|
| `src/constraints.py` / `backend/solver/constraints.py` | Las 9 restricciones con score (R001–R009): **3 duras y 6 blandas, todas con peso 1**. |
| `src/problem_builder.py` / `backend/solver/problem_builder.py` | Generación de franjas y división en sesiones. De aquí salen las reglas estructurales R010–R013 y R016. |
| `src/models.py` / `backend/solver/domain.py` | Variables de planificación y rangos de valores (R014, R015, R017). |
| `src/main.py` | Preprocesamiento CLI: normalización, valores por defecto y catálogo fijo de salones (R020–R029). |
| `backend/corridas/tasks.py`, `backend/academico/importador.py`, serializers, frontend | Validaciones y transformaciones de la ruta SaaS (R030–R038). |
| `backend/corridas/tasks.py`, `src/reportes.py`, `backend/reportes/` | Post-proceso (R040–R046). |

### 1.5 Hallazgos clave

1. **Solo 3 reglas son duras:** conflicto de salón (R001), conflicto de docente (R002) y duración de franja distinta a la de la sesión (R004). **Turno (R003) y disponibilidad del docente (R005) son blandas en el código**, aunque `README.md` (L60–64) las presenta como *Hard*. *(Confirmado.)*
2. **Ninguna regla impide que un mismo grupo tenga dos sesiones simultáneas.** En la práctica lo evita solo de forma indirecta: R007 y R008 empujan a cada grupo a un salón propio, y R001 prohíbe solapes dentro de un salón. *(Confirmado.)*
3. **R006 «Máximo 2 horas materia por día» no limita las horas cuando todas las sesiones son de 1 h.** La CLI usa siempre `bloque_hora = 1`, así que ahí nunca se activa. Además agrupa por `nombre_materia` **sin distinguir grupo**. *(Confirmado.)*
4. **R007, R008 y R009 penalizan por pares de sesiones**, así que el castigo crece de forma cuadrática. Todo par que penaliza R009 también lo penaliza R007 (doble penalización). *(Confirmado.)*
5. **Todos los pesos son la constante 1** (`ONE_HARD` / `ONE_SOFT`). No hay `ConstraintConfiguration`, sobrescritura de pesos, multiplicadores por duración ni recompensas. *(Confirmado.)*
6. **La configuración del solver es la mínima:** solo un límite de tiempo (`spent_limit`). No se configuran fases, semilla ni hilos; se usan los valores por defecto de Timefold 1.24.0b0 (`EnvironmentMode.PHASE_ASSERT`, un solo hilo). *(Confirmado; el algoritmo por defecto es Inferido.)*
7. **La ruta SaaS ignora varios campos de la BD:** `Turno.hora_inicio` y `Turno.hora_fin`, `Salon.tipo` y `Docente.activo`. Un docente sin filas de disponibilidad **no recibe una disponibilidad por defecto** (la CLI sí se la da), así que todas sus sesiones violan R005. *(Confirmado.)*
8. **Una corrida se marca `lista` aunque el score duro sea negativo.** No se comprueba la factibilidad. *(Confirmado.)*
9. **No existen pruebas automatizadas** (ni `ConstraintVerifier`, ni pytest, ni tests de Django o del frontend). *(Confirmado.)*
10. **Con los datos reales hay un conflicto estructural entre R003 y R005.** En 13 combinaciones docente–turno faltan franjas disponibles dentro del turno, lo que fija una cota inferior de **78 puntos soft** inevitables en cualquier solución factible. *(Inferido, ver §4.8.)*
11. **`backend/README.md` (L48–62) está desactualizado:** describe como «pendiente» el bug de solape entre franjas de 1 h y 2 h, pero ese bug ya se corrigió en `src/` y en `backend/` en el commit `7d1470b` (2026-09-09) con `_horarios_se_solapan`. *(Confirmado.)*

---

## 2. Arquitectura y modelo de dominio

### 2.1 Tecnología

| Aspecto | Valor | Fuente | Certeza |
|---|---|---|---|
| Lenguaje del motor | Python 3.12 (`.venv` 3.12.10; imagen `python:3.12-slim-bookworm`) | `.venv/pyvenv.cfg`, `backend/Dockerfile.worker` L4 | Confirmado |
| Timefold (CLI) | `timefold>=1.15.0` (sin fijar). Instalada en `.venv`: **1.24.0b0** | `requirements.txt` L1, `.venv/Lib/site-packages/timefold-1.24.0b0.dist-info` | Confirmado |
| Timefold (SaaS) | `timefold==1.24.0b0`, instalada con `pip install --pre` | `backend/requirements-solver.txt` L7, `backend/Dockerfile.worker` L17 | Confirmado |
| Núcleo Java | `timefold-solver-core-1.24.0.jar`, JPype1 1.5.1 | `.venv/Lib/site-packages/timefold/solver/jars/` | Confirmado |
| JVM | OpenJDK 17 (worker); el README exige JDK 17+ | `backend/Dockerfile.worker` L13, `README.md` | Confirmado |
| API de Timefold | Python, *Constraint Streams* (`@constraint_provider`) | `src/constraints.py` | Confirmado |
| Backend | Django 5.0, DRF, Celery 5.4 (Redis), Postgres 16 | `backend/requirements.txt`, `docker-compose.yml` | Confirmado |
| Frontend | React 19 + Vite + zod (solo captura y visualización) | `frontend/package.json` | Confirmado |

### 2.2 Módulo de planificación

| Archivo | Responsabilidad |
|---|---|
| `src/models.py` = `backend/solver/domain.py` | Dataclasses del dominio Timefold. |
| `src/constraints.py` = `backend/solver/constraints.py` | `ConstraintProvider` con las 9 restricciones y sus funciones auxiliares. |
| `src/problem_builder.py` = `backend/solver/problem_builder.py` | Generación de franjas y sesiones; ensamblado de `HorarioUniversidad`. |
| `src/solver_runner.py` = `backend/solver/solver_runner.py` | `SolverConfig`, `solve()` y explicación del score. |
| `src/main.py` | Carga y normalización de los JSON (CLI), orquestación e impresión. |
| `backend/corridas/tasks.py` | Tarea Celery: traduce filas de Postgres a dataclasses, resuelve y persiste. |
| `backend/academico/importador.py` | Importación de Excel hacia Postgres (validaciones de datos de entrada). |
| `src/reportes.py`, `backend/reportes/pdfs.py`, `backend/reportes/generacion.py` | PDF del resultado (solo presentación). |

### 2.3 Diagramas

#### 2.3.1 Dominio del solver

```mermaid
classDiagram
    direction LR
    class HorarioUniversidad {
        <<planning_solution>>
        +list~Timeslot~ timeslots
        +list~Salon~ salones
        +list~Docente~ docentes
        +list~ClassSession~ sesiones
        +HardSoftScore score
    }
    class ClassSession {
        <<planning_entity>>
        +int id
        +str nombre_materia
        +str grupo
        +str programa_educativo
        +str docente_asignado
        +str turno_materia
        +int duracion_horas
        +Timeslot timeslot
        +Salon salon
    }
    class Timeslot {
        +int id
        +str dia_semana
        +time hora_inicio
        +time hora_fin
        +str turno
        +int duracion_horas
    }
    class Salon {
        +str edificio
        +str numero_interior
        +codigo() str
    }
    class Docente {
        +str nombre
        +dict disponibilidad
    }
    class Materia {
        <<entrada>>
        +str nombre_materia
        +str grupo
        +int horas_por_semana
        +str programa_educativo
        +int bloque_hora
        +str turno
        +str docente_asignado
    }
    HorarioUniversidad "1" *-- "many" ClassSession : sesiones
    HorarioUniversidad "1" *-- "130" Timeslot : timeslots
    HorarioUniversidad "1" *-- "many" Salon : salones
    HorarioUniversidad "1" *-- "many" Docente : docentes
    ClassSession --> Timeslot : variable timeslot
    ClassSession --> Salon : variable salon
    ClassSession ..> Docente : join docente_asignado = nombre
    Materia ..> ClassSession : generar_sesiones 1 a N
```

#### 2.3.2 Flujo de las dos rutas de ejecución

```mermaid
flowchart TD
    subgraph CLI["Ruta A: CLI (src/)"]
        A1["data/asignacion.json"] --> A3["cargar_datos_json()"]
        A2["data/disponibilidad_docentes.json"] --> A3
        A3 --> A4["construir_problema()"]
    end
    subgraph SAAS["Ruta B: SaaS (backend/)"]
        B0["Excel: importar_catalogo_excel() o CRUD DRF"] --> B1[("Postgres")]
        B9["POST /api/corridas/"] --> B2["resolver_horario_task (Celery, cola solver)"]
        B1 --> B2
        B2 --> B3["validaciones: docente, materias, salones"]
        B3 --> B4["construir_problema()"]
    end
    A4 --> S["resolver_horario(): SolverFactory + define_constraints + spent_limit"]
    B4 --> S
    S --> A5["imprimir_resultado(): score, explain, PDFs en outputs/"]
    S --> B5["SesionAsignada + ArchivoGenerado; estado lista"]
```

#### 2.3.3 Persistencia SaaS que alimenta al solver

```mermaid
erDiagram
    INSTITUCION ||--o{ TURNO : define
    INSTITUCION ||--o{ SALON : posee
    INSTITUCION ||--o{ PROGRAMA_EDUCATIVO : ofrece
    INSTITUCION ||--o{ DOCENTE : emplea
    INSTITUCION ||--o{ GRUPO : tiene
    INSTITUCION ||--o{ MATERIA : carga
    INSTITUCION ||--o{ CORRIDA_HORARIO : ejecuta
    PROGRAMA_EDUCATIVO ||--o{ GRUPO : agrupa
    TURNO ||--o{ GRUPO : asigna
    GRUPO ||--o{ MATERIA : cursa
    DOCENTE |o--o{ MATERIA : imparte
    DOCENTE ||--o{ DISPONIBILIDAD_DOCENTE : declara
    CORRIDA_HORARIO ||--o{ SESION_ASIGNADA : produce
    CORRIDA_HORARIO ||--o{ ARCHIVO_GENERADO : produce
```

### 2.4 Entidades del solver

#### 2.4.1 `HorarioUniversidad`

| Atributo | Valor |
|---|---|
| Clase | `HorarioUniversidad` (`@planning_solution`, `@dataclass`) — `src/models.py` L69–84; `backend/solver/domain.py` L78–93 |
| Responsabilidad | Contenedor del problema y de la solución. |
| Identificador | No tiene. |
| Campos | `timeslots: list[Timeslot]` (`ProblemFactCollectionProperty`, `ValueRangeProvider`); `salones: list[Salon]` (`ProblemFactCollectionProperty`, `ValueRangeProvider`); `docentes: list[Docente]` (`ProblemFactCollectionProperty`); `sesiones: list[ClassSession]` (`PlanningEntityCollectionProperty`); `score: HardSoftScore \| None` (`PlanningScore`, por defecto `None`). |
| Obligatorios | `timeslots`, `salones`, `docentes`, `sesiones`. `score` es opcional. |
| Rangos de valores | Los dos `ValueRangeProvider` se definen **a nivel de solución**, sin `id` ni `value_range_provider_refs`. Inferido: Timefold los asocia a cada variable por tipo (`Timeslot` → `timeslots`, `Salon` → `salones`). |
| Certeza | Confirmado (la asociación por tipo es Inferida). |

#### 2.4.2 `ClassSession` (entidad de planificación)

| Atributo | Valor |
|---|---|
| Clase | `ClassSession` (`@planning_entity`, `@dataclass` mutable) — `src/models.py` L55–66; `backend/solver/domain.py` L64–75 |
| Responsabilidad | Una sesión concreta de una materia para un grupo, que hay que colocar en una franja y un salón. |
| Identificador | `id: Annotated[int, PlanningId]`, secuencial desde 1 en el orden de las materias (`generar_sesiones`). `for_each_unique_pair` lo usa para ordenar los pares (A.id < B.id). |
| Campos fijos (hechos) | `nombre_materia`, `grupo`, `programa_educativo`, `docente_asignado`, `turno_materia`, `duracion_horas`. Todos son obligatorios y no tienen valor por defecto. |
| Variables de planificación | `timeslot: Timeslot \| None` y `salon: Salon \| None`. Las dos son `PlanningVariable` sin argumentos, así que `allows_unassigned=False` por defecto (`.venv/Lib/site-packages/timefold/solver/domain/_annotations.py` L163). Valor inicial: `None`. |
| Shadow variables | No hay. Tampoco hay listeners ni variables derivadas. |
| Relaciones | `docente_asignado` (texto) se une con `Docente.nombre` solo en R005. `grupo` y `nombre_materia` son textos libres: no hay entidad `Grupo` dentro del solver. |
| Campos sin efecto en el score | `programa_educativo` (solo aparece en los PDF). |
| Rangos permitidos | `timeslot` ∈ las 130 franjas (R016); `salon` ∈ todos los salones (R017). No hay filtros por entidad. |
| Certeza | Confirmado. |

#### 2.4.3 `Timeslot`

| Atributo | Valor |
|---|---|
| Clase | `Timeslot` (`@dataclass(frozen=True)`) — `src/models.py` L45–52; `backend/solver/domain.py` L54–61 |
| Responsabilidad | Franja horaria candidata. Cada franja tiene asignado un turno (MATUTINO o VESPERTINO). |
| Identificador | `id: int`, secuencial (sin `PlanningId`). La igualdad compara todos los campos (dataclass). |
| Campos | `dia_semana` ∈ {LUNES, MARTES, MIERCOLES, JUEVES, VIERNES}; `hora_inicio` y `hora_fin` (`datetime.time`); `turno` ∈ {MATUTINO, VESPERTINO}; `duracion_horas` ∈ {1, 2}. |
| Origen | `generar_timeslots()` (R010–R012). **No viene de la BD.** |
| Cardinalidad | 130 = 5 días × 2 turnos × (7 franjas de 1 h + 6 de 2 h). |
| Certeza | Confirmado. |

#### 2.4.4 `Salon`

| Atributo | Valor |
|---|---|
| Clase | `Salon` (`@dataclass(frozen=True)`) — `src/models.py` L24–31; `backend/solver/domain.py` L33–40 |
| Responsabilidad | Aula candidata para una sesión. |
| Identificador | Valor compuesto (`edificio`, `numero_interior`); la igualdad es por valor. `codigo` = `"{edificio}-{numero_interior}"`. |
| Campos | `edificio`, `numero_interior`. **No tiene capacidad ni tipo dentro del solver.** |
| Origen | CLI: 68 salones fijos (R026). SaaS: `tenants.Salon` de la institución (R035: `tipo` se descarta). |
| Certeza | Confirmado. |

#### 2.4.5 `Docente`

| Atributo | Valor |
|---|---|
| Clase | `Docente` (`@dataclass(frozen=True)`) — `src/models.py` L18–21; `backend/solver/domain.py` L27–30 |
| Responsabilidad | Llevar la disponibilidad que evalúa R005. |
| Identificador | `nombre: str`. Es la clave del join con `ClassSession.docente_asignado`. |
| Campos | `disponibilidad: dict[str, list[dict[str, str]]]` con la forma `{"LUNES": [{"inicio": "HH:MM", "fin": "HH:MM"}, ...]}`. |
| Notas | R002 (conflicto de docente) **no usa esta entidad**: compara el texto `docente_asignado`. Los docentes de la lista que no tienen sesiones no tienen efecto. |
| Certeza | Confirmado. |

#### 2.4.6 `Materia` (entrada)

| Atributo | Valor |
|---|---|
| Clase | `Materia` (`@dataclass(frozen=True)`) — `src/models.py` L34–42; `backend/solver/domain.py` L43–51 |
| Responsabilidad | Carga académica de entrada; `generar_sesiones()` la convierte en sesiones. |
| Campos | `nombre_materia`, `grupo`, `horas_por_semana`, `programa_educativo`, `bloque_hora`, `turno`, `docente_asignado`. Todos obligatorios. |
| Certeza | Confirmado. |

### 2.5 Modelos Django y su paso al solver (ruta SaaS)

| Modelo (archivo) | Campo | ¿Llega al solver? | Cómo |
|---|---|---|---|
| `academico.Materia` (`backend/academico/models.py` L99–122) | `nombre` | Sí | → `nombre_materia` |
| | `horas_por_semana` (PositiveSmallInteger, admite 0) | Sí | → `horas_por_semana` |
| | `bloque_hora` (PositiveSmallInteger, por defecto 1, admite 0) | Sí | → `bloque_hora` |
| | `docente` (FK que admite null) | Sí; es obligatorio en la práctica (R030) | → `docente_asignado = docente.nombre` |
| | `grupo` (FK) | Sí | → `grupo = grupo.nombre`; `programa_educativo = grupo.programa_educativo.nombre`; `turno = grupo.turno.nombre.upper()` |
| `academico.Grupo` (L76–96) | `turno` (FK a `tenants.Turno`) | Solo el nombre | R033 |
| `tenants.Turno` (`backend/tenants/models.py` L23–39) | `hora_inicio`, `hora_fin` | **No** | Se ignoran (R033) |
| `academico.Docente` (L23–47) | `nombre` | Sí | → `Docente.nombre` |
| | `activo` | **No** | No se filtra (R035) |
| `academico.DisponibilidadDocente` (L50–73) | `dia_semana`, `hora_inicio`, `hora_fin` | Sí | → `disponibilidad` (R034) |
| `tenants.Salon` (L42–66) | `edificio`, `numero_interior` | Sí | → `Salon` |
| | `tipo` (aula/laboratorio) | **No** | Se ignora (R035) |
| `corridas.CorridaHorario` (`backend/corridas/models.py` L5–43) | `estado`, `score`, `total_sesiones`, `sesiones_asignadas`, `mensaje_error` | Salida | R041 |
| `corridas.SesionAsignada` (L46–80) | nombres + día, horas, salón | Salida | R042 |

---

## 3. Inventario exhaustivo de restricciones

### 3.1 Tabla resumen

| ID | Nombre (`as_constraint` o símbolo) | Tipo semántico | Nivel | Peso | Unidad del castigo | Implementación |
|---|---|---|---|---|---|---|
| R001 | Conflicto de salón | PENALIZACIÓN DURA | hard | 1 | por par de sesiones solapadas | `conflicto_salon` |
| R002 | Conflicto de docente | PENALIZACIÓN DURA | hard | 1 | por par de sesiones solapadas | `conflicto_docente` |
| R003 | Sesión fuera de turno | PREFERENCIA BLANDA, DEPENDIENTE DE DATOS | soft | 1 | por sesión | `turno_incorrecto` |
| R004 | Duración de sesión inválida | PENALIZACIÓN DURA | hard | 1 | por sesión | `duracion_incorrecta` |
| R005 | Docente no disponible | PREFERENCIA BLANDA, DEPENDIENTE DE DATOS | soft | 1 | por sesión | `docente_no_disponible` |
| R006 | Máximo 2 horas materia por día | PREFERENCIA BLANDA | soft | 1 | por par | `maximo_horas_materia_por_dia` |
| R007 | Grupo en múltiples salones | PREFERENCIA BLANDA | soft | 1 | por par | `grupo_mismo_salon` |
| R008 | Distribución de grupos por salón | PREFERENCIA BLANDA, DEPENDIENTE DE DATOS (nº de salones) | soft | 1 | por par | `distribuir_grupos_en_salones` |
| R009 | Cambio de salón en sesiones consecutivas | PREFERENCIA BLANDA | soft | 1 | por par | `evitar_cambio_salon_consecutivo` |
| R010 | Solo lunes a viernes | PROHIBICIÓN ESTRUCTURAL | — | — | — | `DIAS_SEMANA` |
| R011 | Ventanas de turno 07–14 / 14–21; inicio en hora exacta; sin cruzar las 14:00 | PROHIBICIÓN ESTRUCTURAL | — | — | — | `TURNOS`, `generar_timeslots` |
| R012 | Solo franjas de 1 h o 2 h | PROHIBICIÓN ESTRUCTURAL | — | — | — | `generar_timeslots` |
| R013 | División de la materia en sesiones | PROHIBICIÓN ESTRUCTURAL (fija N y duraciones) | — | — | — | `_split_sesiones` |
| R014 | Asignación obligatoria de franja y salón | PROHIBICIÓN ESTRUCTURAL | — | — | — | `PlanningVariable` (`allows_unassigned=False`) |
| R015 | Docente, grupo, turno y duración fijos | PROHIBICIÓN ESTRUCTURAL | — | — | — | campos no variables de `ClassSession` |
| R016 | Rango de franjas compartido (130) | PROHIBICIÓN ESTRUCTURAL | — | — | — | `ValueRangeProvider` `timeslots` |
| R017 | Rango de salones compartido, sin tipo ni capacidad | PROHIBICIÓN ESTRUCTURAL, DEPENDIENTE DE DATOS | — | — | — | `ValueRangeProvider` `salones` |

Las reglas R020–R046, externas a Timefold, se detallan en §8. Las reglas sugeridas S001–S009 están en §11.3.

### 3.2 Restricciones del `ConstraintProvider`

`define_constraints` (`src/constraints.py` L75–87; `backend/solver/constraints.py` L77–89) registra exactamente estas 9 restricciones y en este orden. Cada una se implementa con Constraint Streams y `penalize(...)` de peso constante, sin *match weigher*.

**Semántica común (Confirmado en el paquete instalado):** `for_each(ClassSession)` y `for_each_unique_pair(ClassSession, ...)` descartan las entidades que tengan **alguna** variable genuina en `None` (`.venv/Lib/site-packages/timefold/solver/score/_constraint_factory.py` L31–56). Por eso los filtros `is not None` de las lambdas son defensivos y redundantes, y **una sesión con solo una de las dos variables asignada no participa en ninguna restricción**. Este caso solo puede darse si el solver termina en plena fase de construcción.

**Funciones auxiliares comunes** (`src/constraints.py`; en backend, +2 líneas):

| Función | Líneas (src) | Semántica exacta |
|---|---|---|
| `_hora_a_minutos(valor_hora)` | L17–26 | Minutos desde las 00:00. Acepta `datetime.time` (`hour`/`minute`), `java.time.LocalTime` (`getHour`/`getMinute`) o el texto `"HH:MM"`. |
| `_en_rango_disponibilidad(disp, ts)` | L29–39 | `True` si existe **un** bloque `b` en `disp[ts.dia_semana]` con `b.inicio ≤ ts.inicio` **y** `ts.fin ≤ b.fin` (contención cerrada en un solo bloque; los bloques no se fusionan). Los bloques se parsean con `strptime(..., "%H:%M")`. |
| `_docente_disponible(s, d)` | L42–45 | `True` si `s.timeslot is None`; en otro caso, `_en_rango_disponibilidad`. |
| `_horarios_se_solapan(t1, t2)` | L48–61 | Falso si los días difieren. Si no, `inicio1 < fin2 and inicio2 < fin1` (intervalos semiabiertos: tocarse no es solaparse). |
| `_sesiones_consecutivas(s1, s2)` | L64–72 | `fin_1 == inicio_2 or fin_2 == inicio_1` en minutos. **No compara el día**: el día ya lo iguala el `Joiner` de R009. |

---

#### R001 — Conflicto de salón

| Campo | Valor |
|---|---|
| ID | R001 |
| Nombre | `"Conflicto de salón"` |
| Categoría | **Dura**: PENALIZACIÓN DURA (no es una prohibición estructural). |
| Descripción funcional | Dos sesiones en el mismo salón no deben coincidir, ni siquiera en parte, el mismo día. |
| Justificación de negocio | No figura en el código. `README.md` L62 la presenta como *Hard*: «Un salón no puede tener dos sesiones al mismo tiempo». El docstring de `_horarios_se_solapan` explica la corrección técnica. |
| Entidades y campos | `ClassSession.salon`; `ClassSession.timeslot.{dia_semana, hora_inicio, hora_fin}`. |
| Condición de activación | Cada par único (A.id < B.id) de sesiones totalmente asignadas con `Joiners.equal(salon)` y `Joiners.equal(timeslot.dia_semana)`. |
| Condición de infracción | `_horarios_se_solapan(A.timeslot, B.timeslot)` es verdadero. |
| Consecuencia | Resta 1 en el nivel hard: la solución es infactible. |
| Penalización | `HardSoftScore.ONE_HARD`. |
| Unidad y magnitud | 1 punto hard por **par**, sin importar cuánto dure el solape ni cuántas horas comparten. |
| Frecuencia | Una vez por cada par infractor (se reevalúa de forma incremental en cada movimiento). |
| Excepciones | Ninguna. También se penalizan sesiones del mismo grupo o del mismo docente (no se contemplan clases compartidas). |
| Implementación | `conflicto_salon` — [src/constraints.py#L90-L107](../src/constraints.py#L90-L107); [backend/solver/constraints.py#L92-L109](../backend/solver/constraints.py#L92-L109). |
| Ejemplo válido | A-101: S1 LUNES 07:00–08:00 y S2 LUNES 08:00–09:00 → 0 hard (fin = inicio no es solape). |
| Ejemplo inválido | A-101: S1 LUNES 07:00–09:00 (2 h) y S2 LUNES 08:00–09:00 → −1 hard. |
| Certeza | **Confirmado.** Historia: hasta `f23d0bb` el join era `Joiners.equal(lambda s: s.timeslot)` (igualdad de objeto) y no detectaba solapes entre franjas de 1 h y 2 h. Se corrigió en `7d1470b`. |

#### R002 — Conflicto de docente

| Campo | Valor |
|---|---|
| ID | R002 |
| Nombre | `"Conflicto de docente"` |
| Categoría | **Dura**: PENALIZACIÓN DURA. |
| Descripción funcional | Un docente no debe impartir dos sesiones que coincidan el mismo día. |
| Justificación de negocio | No figura en el código. `README.md` L61: «Un docente no puede impartir dos sesiones al mismo tiempo» (*Hard*). |
| Entidades y campos | `ClassSession.docente_asignado` (texto); `ClassSession.timeslot`. |
| Condición de activación | Cada par único de sesiones asignadas con `Joiners.equal(docente_asignado)` y `Joiners.equal(timeslot.dia_semana)`. |
| Condición de infracción | `_horarios_se_solapan(A.timeslot, B.timeslot)`. |
| Consecuencia | −1 hard: la solución es infactible. |
| Penalización | `HardSoftScore.ONE_HARD`. |
| Unidad y magnitud | 1 punto hard por par. Tres sesiones del mismo docente a la misma hora suman −3 hard (3 pares). |
| Frecuencia | Por par infractor. |
| Excepciones | Ninguna. Un docente que dé la misma materia a dos grupos juntos (p. ej. grupos `*-DUAL`) también se penaliza (P021). |
| Identidad del docente | Es **el texto** `docente_asignado`. CLI: nombre normalizado sin acentos y en minúsculas (R021). SaaS: `Docente.nombre` tal cual, así que dos filas con grafías distintas cuentan como dos docentes (riesgo R036). |
| Implementación | `conflicto_docente` — [src/constraints.py#L110-L126](../src/constraints.py#L110-L126); [backend/solver/constraints.py#L112-L128](../backend/solver/constraints.py#L112-L128). |
| Ejemplo válido | D1: LUNES 07–08 (A-101) y LUNES 08–09 (B-201) → 0 hard. |
| Ejemplo inválido | D1: LUNES 07–08 (A-101) y LUNES 07–08 (B-201) → −1 hard. |
| Certeza | **Confirmado.** Se corrigió en el mismo commit que R001. |

#### R003 — Sesión fuera de turno

| Campo | Valor |
|---|---|
| ID | R003 |
| Nombre | `"Sesión fuera de turno"` |
| Categoría | **Blanda**: PREFERENCIA BLANDA, DEPENDIENTE DE DATOS. |
| Descripción funcional | Se prefiere que cada sesión caiga en una franja del mismo turno que su materia o grupo. |
| Justificación de negocio | No figura en el código. **Discrepancia:** `README.md` L63 la presenta como *Hard* («La sesión debe estar dentro del turno de la materia»), pero el código usa `ONE_SOFT` (P001). |
| Entidades y campos | `ClassSession.turno_materia`; `Timeslot.turno`. |
| Condición de activación | Toda sesión asignada (`for_each`). |
| Condición de infracción | `s.turno_materia.upper() != s.timeslot.turno.upper()`. |
| Consecuencia | −1 soft. La sesión se mantiene en esa franja si así mejora el total. |
| Penalización | `HardSoftScore.ONE_SOFT`. |
| Unidad y magnitud | 1 punto soft por sesión, sin importar su duración ni cuánto se aleje del turno. |
| Frecuencia | Por sesión. |
| Excepciones | Ninguna. |
| Dependencia de datos | `turno_materia` se obtiene del JSON (CLI, R022) o de `Grupo.turno.nombre.upper()` (SaaS, R033). Si el nombre del turno no es exactamente `MATUTINO` o `VESPERTINO` tras pasarlo a mayúsculas, **todas** las sesiones de ese grupo se penalizan de forma inevitable. |
| Implementación | `turno_incorrecto` — [src/constraints.py#L129-L137](../src/constraints.py#L129-L137); [backend/solver/constraints.py#L131-L139](../backend/solver/constraints.py#L131-L139). |
| Ejemplo válido | Sesión MATUTINO en LUNES 13:00–14:00 (franja MATUTINO) → 0. |
| Ejemplo inválido | Sesión MATUTINO en LUNES 14:00–15:00 (franja VESPERTINO) → −1 soft. |
| Evidencia histórica | El PDF `outputs/grupos/horario_1ATM1.pdf` (generado el 28/04/2026 con una versión del código que no está en el repositorio) muestra el grupo matutino 1ATM1 con clases a las 15:00, 16:00, 17:00 y 19:00. Es coherente con que R003 sea blanda. |
| Certeza | **Confirmado** (código). La intención de negocio está PENDIENTE DE CONFIRMACIÓN (P001). |

#### R004 — Duración de sesión inválida

| Campo | Valor |
|---|---|
| ID | R004 |
| Nombre | `"Duración de sesión inválida"` |
| Categoría | **Dura**: PENALIZACIÓN DURA. Funciona como una restricción de dominio, pero Timefold **sí** explora durante la búsqueda las franjas de duración distinta. |
| Descripción funcional | La duración de la franja debe coincidir con la duración de la sesión. |
| Justificación de negocio | No documentada. Es necesaria porque el rango de franjas mezcla franjas de 1 h y de 2 h para todas las sesiones (R016). |
| Entidades y campos | `ClassSession.duracion_horas`; `Timeslot.duracion_horas`. |
| Condición de activación | Toda sesión asignada. |
| Condición de infracción | `s.duracion_horas != s.timeslot.duracion_horas`. |
| Consecuencia | −1 hard. |
| Penalización | `HardSoftScore.ONE_HARD`. |
| Unidad y magnitud | 1 punto hard por sesión. |
| Frecuencia | Por sesión. |
| Excepciones | Ninguna. Si `duracion_horas ∉ {1, 2}` (posible en SaaS con `bloque_hora ≥ 3` por API, R037), la infracción es **inevitable** y el problema queda infactible. |
| Implementación | `duracion_incorrecta` — [src/constraints.py#L140-L148](../src/constraints.py#L140-L148); [backend/solver/constraints.py#L142-L150](../backend/solver/constraints.py#L142-L150). |
| Ejemplo válido | Sesión de 2 h en LUNES 07:00–09:00 → 0. |
| Ejemplo inválido | Sesión de 1 h en LUNES 07:00–09:00 → −1 hard. |
| Certeza | **Confirmado.** |

#### R005 — Docente no disponible

| Campo | Valor |
|---|---|
| ID | R005 |
| Nombre | `"Docente no disponible"` |
| Categoría | **Blanda**: PREFERENCIA BLANDA, DEPENDIENTE DE DATOS. |
| Descripción funcional | Se prefiere que cada sesión caiga dentro de un bloque de disponibilidad declarado por su docente. |
| Justificación de negocio | No figura en el código. **Discrepancia:** `README.md` L64 la presenta como *Hard* («El docente asignado debe estar disponible en el espacio seleccionado»), pero el código usa `ONE_SOFT` (P002). |
| Entidades y campos | `ClassSession.docente_asignado`, `ClassSession.timeslot`; `Docente.nombre`, `Docente.disponibilidad`. |
| Condición de activación | `for_each(ClassSession).join(Docente, Joiners.equal(s.docente_asignado, d.nombre))`: toda sesión asignada **que tenga un `Docente` con el mismo nombre**. |
| Condición de infracción | `not _en_rango_disponibilidad(d.disponibilidad, s.timeslot)`. No hay ningún bloque del día que contenga por completo `[inicio, fin]` de la franja. Si el día no aparece en el diccionario, también es infracción. |
| Consecuencia | −1 soft. |
| Penalización | `HardSoftScore.ONE_SOFT`. |
| Unidad y magnitud | 1 punto soft por sesión, aunque solo una parte de la sesión quede fuera del bloque. |
| Frecuencia | Por sesión. |
| Excepciones | (a) Si no existe ningún `Docente` con ese `nombre`, el join elimina la sesión y **nunca se penaliza**. Esto es Inferido de la semántica de `join` y no puede ocurrir en ninguna de las dos rutas actuales. (b) No se fusionan bloques contiguos: con disponibilidad `[07:00–08:00, 08:00–09:00]`, una sesión de 07:00 a 09:00 se penaliza. |
| Riesgo técnico | `strptime(..., "%H:%M")` es estricto. Un bloque con segundos (`"07:00:00"`) lanzaría `ValueError` al calcular el score. Hoy no ocurre porque ambas rutas normalizan a `HH:MM` (R024, R034). *(Inferido.)* |
| Dependencia de datos | CLI: disponibilidad del JSON o, si falta, una disponibilidad por defecto según el turno (R025). SaaS: filas `DisponibilidadDocente`; sin filas, la disponibilidad queda vacía y **todas las sesiones se penalizan** (R034). |
| Implementación | `docente_no_disponible` — [src/constraints.py#L151-L158](../src/constraints.py#L151-L158); [backend/solver/constraints.py#L153-L160](../backend/solver/constraints.py#L153-L160). |
| Ejemplo válido | Disponibilidad LUNES 07:00–09:00 y sesión LUNES 08:00–09:00 → 0. |
| Ejemplo inválido | La misma disponibilidad y sesión LUNES 08:00–10:00 → −1 soft. |
| Certeza | **Confirmado** (código). La intención está PENDIENTE (P002). |

#### R006 — Máximo 2 horas materia por día

| Campo | Valor |
|---|---|
| ID | R006 |
| Nombre | `"Máximo 2 horas materia por día"` |
| Categoría | **Blanda**: PREFERENCIA BLANDA. |
| Descripción funcional (según el código) | Penaliza cada par de sesiones con el mismo `nombre_materia` el mismo día cuyas duraciones sumen más de 2 h. |
| Justificación de negocio | No documentada más allá del nombre. |
| Entidades y campos | `ClassSession.nombre_materia`, `ClassSession.duracion_horas` (de la sesión, no de la franja); `Timeslot.dia_semana`. |
| Condición de activación | Cada par único de sesiones asignadas con `Joiners.equal(nombre_materia)` y `Joiners.equal(timeslot.dia_semana)`. **No se iguala el grupo ni el docente.** |
| Condición de infracción | `A.duracion_horas + B.duracion_horas > 2`. |
| Consecuencia | −1 soft por par. |
| Penalización | `HardSoftScore.ONE_SOFT`. |
| Unidad y magnitud | Por par. Para una materia `n` y un día `d`, con `a` sesiones de 1 h y `b` sesiones de 2 h: castigo = `b·(b−1)/2 + a·b`. Los pares 1 h + 1 h **nunca** se penalizan. |
| Frecuencia | Por par. |
| Excepciones e inconsistencias | (1) **El nombre no coincide con el comportamiento:** tres sesiones de 1 h de la misma materia el mismo día (3 h) no se penalizan. (2) **En la CLI nunca se activa**, porque `bloque_hora = 1` siempre (R023). (3) **Mezcla grupos:** dos grupos distintos con la misma asignatura el mismo día se penalizan entre sí si alguna sesión dura 2 h. En `data/asignacion.json` hay 62 asignaturas cuyo nombre se repite en más de un grupo (p. ej. `FUNDAMENTOS MATEMÁTICOS (I-3)` en 1ATM1, 1ATM2 y 1MIN1). |
| Implementación | `maximo_horas_materia_por_dia` — [src/constraints.py#L161-L177](../src/constraints.py#L161-L177); [backend/solver/constraints.py#L163-L179](../backend/solver/constraints.py#L163-L179). |
| Ejemplo válido | Materia X con dos sesiones de 1 h el LUNES → 0. También tres sesiones de 1 h el LUNES → 0. |
| Ejemplo inválido | Materia X (5 h, bloque 2 → [2, 2, 1]) con las tres sesiones el LUNES → pares (2,2), (2,1) y (2,1) → −3 soft. |
| Certeza | **Confirmado** (comportamiento). La intención está PENDIENTE (P004). |

#### R007 — Grupo en múltiples salones

| Campo | Valor |
|---|---|
| ID | R007 |
| Nombre | `"Grupo en múltiples salones"` |
| Categoría | **Blanda**: PREFERENCIA BLANDA. |
| Descripción funcional | Se prefiere que todas las sesiones de un grupo, en toda la semana, usen el mismo salón («salón base»). |
| Justificación de negocio | No documentada. |
| Entidades y campos | `ClassSession.grupo`, `ClassSession.salon`. |
| Condición de activación | Cada par único de sesiones asignadas con `Joiners.equal(grupo)`. **Sin join por día:** cuenta toda la semana. |
| Condición de infracción | `A.salon != B.salon`. |
| Consecuencia | −1 soft por par. |
| Penalización | `HardSoftScore.ONE_SOFT`. |
| Unidad y magnitud | Por par. Para un grupo con `n` sesiones y `c_r` sesiones en el salón `r`: castigo = `n(n−1)/2 − Σ_r c_r(c_r−1)/2`. Crece de forma cuadrática: si un grupo de 31 sesiones mueve 1 sesión a otro salón, suma −30 soft. |
| Frecuencia | Por par. |
| Excepciones | Ninguna (tampoco para laboratorios: `Salon.tipo` no existe en el solver). |
| Relación con otras reglas | Contiene a R009: todo par de R009 también cuenta aquí. Combinada con R001, evita de forma indirecta que un grupo tenga clases simultáneas (ver hallazgo 2). |
| Implementación | `grupo_mismo_salon` — [src/constraints.py#L180-L189](../src/constraints.py#L180-L189); [backend/solver/constraints.py#L182-L191](../backend/solver/constraints.py#L182-L191). |
| Ejemplo válido | Grupo G con 4 sesiones, todas en A-101 → 0. |
| Ejemplo inválido | 3 en A-101 y 1 en B-201 → −3 soft. Repartidas 2 y 2 → −4 soft. |
| Certeza | **Confirmado.** |

#### R008 — Distribución de grupos por salón

| Campo | Valor |
|---|---|
| ID | R008 |
| Nombre | `"Distribución de grupos por salón"` |
| Categoría | **Blanda**: PREFERENCIA BLANDA, DEPENDIENTE DE DATOS (cuántos salones hay frente a cuántos grupos). |
| Descripción funcional (según el código) | Penaliza cada par de sesiones de **grupos distintos** que usan el **mismo salón el mismo día**, aunque sea a horas diferentes y aunque sea un grupo matutino y otro vespertino. |
| Justificación de negocio | No documentada. El nombre sugiere «repartir los grupos entre salones». |
| Entidades y campos | `ClassSession.grupo`, `ClassSession.salon`, `Timeslot.dia_semana`. |
| Condición de activación | Cada par único de sesiones asignadas con `Joiners.equal(dia_semana)` y `Joiners.equal(salon)`. |
| Condición de infracción | `A.grupo != B.grupo`. **No se comprueba solape horario.** |
| Consecuencia | −1 soft por par. |
| Penalización | `HardSoftScore.ONE_SOFT`. |
| Unidad y magnitud | Por par. Para un día `d` y un salón `r`, con `c_g` sesiones del grupo `g` y `S = Σ_g c_g`: castigo = `(S² − Σ_g c_g²)/2`. |
| Frecuencia | Por par. |
| Excepciones | Ninguna. |
| Efecto práctico | Si hay al menos tantos salones como grupos, el óptimo de R007 + R008 es 0 (cada grupo en su propio salón). Con los datos de la CLI hay 39 grupos y 68 salones. Si hay menos salones que grupos, el castigo es inevitable y cuadrático. |
| Implementación | `distribuir_grupos_en_salones` — [src/constraints.py#L192-L210](../src/constraints.py#L192-L210); [backend/solver/constraints.py#L194-L212](../backend/solver/constraints.py#L194-L212). |
| Ejemplo válido | LUNES, A-101: solo sesiones de G1 → 0. |
| Ejemplo inválido | LUNES, A-101: G1 con 3 sesiones (07, 08, 09 h) y G2 con 2 (15, 16 h) → 3 × 2 = −6 soft. |
| Certeza | **Confirmado** (comportamiento). La intención está PENDIENTE (P006). |

#### R009 — Cambio de salón en sesiones consecutivas

| Campo | Valor |
|---|---|
| ID | R009 |
| Nombre | `"Cambio de salón en sesiones consecutivas"` |
| Categoría | **Blanda**: PREFERENCIA BLANDA. |
| Descripción funcional | Se prefiere que un grupo no cambie de salón entre dos sesiones seguidas del mismo día. |
| Justificación de negocio | No documentada. |
| Entidades y campos | `ClassSession.grupo`, `ClassSession.salon`, `Timeslot.{dia_semana, hora_inicio, hora_fin}`. |
| Condición de activación | Cada par único de sesiones asignadas con `Joiners.equal(grupo)` y `Joiners.equal(dia_semana)`. |
| Condición de infracción | `A.salon != B.salon` **y** `_sesiones_consecutivas(A, B)` (`fin_A == inicio_B` o `fin_B == inicio_A`). |
| Consecuencia | −1 soft por par. |
| Penalización | `HardSoftScore.ONE_SOFT`. |
| Unidad y magnitud | Por par. Como R007 también penaliza ese par, un cambio de salón entre sesiones consecutivas cuesta en total **−2 soft** (más los demás pares de R007). |
| Frecuencia | Por par. |
| Excepciones | Ninguna. Un hueco (p. ej. 07–08 y 09–10) no cuenta como consecutivo. |
| Implementación | `evitar_cambio_salon_consecutivo` — [src/constraints.py#L213-L230](../src/constraints.py#L213-L230); [backend/solver/constraints.py#L215-L232](../backend/solver/constraints.py#L215-L232). |
| Ejemplo válido | G1: LUNES 07–08 A-101 y 08–09 A-101 → 0. |
| Ejemplo inválido | G1: LUNES 07–08 A-101 y 08–09 B-201 → R009 −1 y R007 −1, total −2 soft. |
| Certeza | **Confirmado.** La duplicación con R007 está documentada; su intención está PENDIENTE (P007). |

### 3.3 Reglas estructurales (implícitas en el modelo)

Estas reglas **no aparecen en el score**: definen qué asignaciones se pueden representar. En CP-SAT se traducen en dominios de variables, no en penalizaciones.

#### R010 — Solo días hábiles de lunes a viernes

| Campo | Valor |
|---|---|
| Categoría | PROHIBICIÓN ESTRUCTURAL. |
| Descripción | Solo se generan franjas para `DIAS_SEMANA = ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES"]`. Ninguna sesión puede caer en sábado o domingo. |
| Condición e infracción | No hay infracción posible: el valor no existe. Una disponibilidad declarada para `SABADO` (posible en la CLI, R024) se ignora. |
| Implementación | `src/problem_builder.py` L6; `backend/solver/problem_builder.py` L16. |
| Válido / inválido | LUNES 07–08 existe. SABADO 07–08 no existe. |
| Certeza | Confirmado. |

#### R011 — Ventanas de turno, inicio en hora exacta y sin cruzar las 14:00

| Campo | Valor |
|---|---|
| Categoría | PROHIBICIÓN ESTRUCTURAL (configuración fija en el código). |
| Descripción | `TURNOS = {"MATUTINO": (07:00, 14:00), "VESPERTINO": (14:00, 21:00)}`. Las franjas empiezan en hora exacta, con paso de 1 h, y **caben enteras dentro de su ventana**. Por tanto: (a) ninguna sesión empieza antes de las 07:00 ni termina después de las 21:00; (b) **no existe la franja de 2 h 13:00–15:00**; (c) el turno de una franja depende de su ventana: 13:00–14:00 es MATUTINO y 14:00–15:00 es VESPERTINO. |
| Dependencia de configuración | Está fija en el código. La ruta SaaS **no** lee `tenants.Turno.hora_inicio/hora_fin` (docstring de `backend/solver/problem_builder.py` L1–10, «brecha #8 del roadmap»). |
| Implementación | `TURNOS` y `generar_timeslots()` — `src/problem_builder.py` L7–10 y L23–47; `backend/solver/problem_builder.py` L17–20 y L33–57. |
| Válido / inválido | Franja de 2 h 12:00–14:00 (MATUTINO) existe. 13:00–15:00 no existe. 06:00–07:00 no existe. |
| Certeza | Confirmado. Si cruzar las 14:00 debe estar prohibido es PENDIENTE (P020). |

#### R012 — Solo franjas de 1 h y 2 h

| Campo | Valor |
|---|---|
| Categoría | PROHIBICIÓN ESTRUCTURAL. |
| Descripción | `for duracion in (1, 2)`. Por día y turno hay 7 franjas de 1 h y 6 de 2 h, 26 por día y **130 en total**. Ids: el bucle recorre día → turno (MATUTINO y luego VESPERTINO) → duración (1 y luego 2) → hora de inicio. Por ejemplo, LUNES MATUTINO 1 h = ids 1–7 (07:00…13:00); LUNES MATUTINO 2 h = 8–13; LUNES VESPERTINO 1 h = 14–20; LUNES VESPERTINO 2 h = 21–26; MARTES empieza en 27. |
| Implementación | `generar_timeslots()` (ver R011). |
| Certeza | Confirmado (conteo derivado del bucle y verificado con un script). |

#### R013 — División de la materia en sesiones

| Campo | Valor |
|---|---|
| Categoría | PROHIBICIÓN ESTRUCTURAL: fija antes de resolver cuántas sesiones hay y cuánto dura cada una. |
| Descripción | `_split_sesiones(horas, bloque)`: mientras quede tiempo, si `restante ≥ bloque` se añade una sesión de `bloque` h; si no, una de 1 h. |
| Ejemplos | (5, 2) → [2, 2, 1]; (3, 2) → [2, 1]; (4, 1) → [1, 1, 1, 1]; (1, 2) → [1]; (4, 3) → [3, 1]; (0, b) → []. |
| Casos patológicos | `bloque_hora = 0` con `horas > 0` → **bucle infinito** (siempre `restante ≥ 0`, así que se añaden sesiones de 0 h sin parar). `bloque_hora ≥ 3` → sesiones de 3 h o más, que R004 hace inviables. *(Confirmado por lectura del código; no se ejecutó.)* |
| Implementación | `src/problem_builder.py` L13–20 y L50–69; `backend/solver/problem_builder.py` L23–30 y L60–79. |
| Certeza | Confirmado. |

#### R014 — Asignación obligatoria de franja y salón

| Campo | Valor |
|---|---|
| Categoría | PROHIBICIÓN ESTRUCTURAL. |
| Descripción | Las dos variables son `PlanningVariable` con `allows_unassigned=False` (valor por defecto). La fase constructiva asigna valor a todas las variables. No existe la opción «no programar esta sesión» ni ninguna penalización por dejarla sin asignar. |
| Excepción | Si el límite de tiempo termina en plena fase constructiva, `solve()` puede devolver sesiones con `None` o incluso la solución original con `score = None` (docstring de `.venv/Lib/site-packages/timefold/solver/_solver.py` L82–101). Ver R040. |
| Implementación | `src/models.py` L65–66; `backend/solver/domain.py` L74–75. |
| Certeza | Confirmado (anotación). La asignación completa en la fase constructiva es Inferida del comportamiento estándar del framework. |

#### R015 — Docente, grupo, turno y duración fijos por sesión

| Campo | Valor |
|---|---|
| Categoría | PROHIBICIÓN ESTRUCTURAL. |
| Descripción | `docente_asignado`, `grupo`, `turno_materia`, `duracion_horas`, `nombre_materia` y `programa_educativo` son datos de la sesión. **El solver no asigna ni cambia docentes.** |
| Implementación | `ClassSession` en `src/models.py` L58–64. |
| Certeza | Confirmado. |

#### R016 — Rango de franjas compartido

| Campo | Valor |
|---|---|
| Categoría | PROHIBICIÓN ESTRUCTURAL. |
| Descripción | Toda sesión puede tomar cualquiera de las 130 franjas. Las incompatibilidades de duración (R004) y turno (R003) se **penalizan, no se excluyen** del rango. |
| Implementación | `HorarioUniversidad.timeslots` (`ValueRangeProvider`). |
| Certeza | Confirmado. |

#### R017 — Rango de salones compartido, sin tipo ni capacidad

| Campo | Valor |
|---|---|
| Categoría | PROHIBICIÓN ESTRUCTURAL, DEPENDIENTE DE DATOS. |
| Descripción | Toda sesión puede usar cualquier salón de la lista. No hay capacidad, tipo (aula o laboratorio) ni relación salón–materia. |
| Implementación | `HorarioUniversidad.salones` (`ValueRangeProvider`). CLI: 68 salones (R026). SaaS: los `tenants.Salon` de la institución. |
| Certeza | Confirmado. |

---

## 4. Sistema de puntuación

### 4.1 Tipo de score

- **`HardSoftScore`**, con dos niveles enteros: `hard_score` y `soft_score` (`src/models.py` L84; clase en `.venv/Lib/site-packages/timefold/solver/score/_score.py` L79).
- Formato de texto: `f"{hard}hard/{soft}soft"` (mismo archivo, `__str__`), por ejemplo `0hard/-78soft`. Ese texto es el que se guarda en `CorridaHorario.score` y en el pie de los PDF.
- En Timefold 1.24 la clase Python `HardSoftScore` **no tiene `init_score`**. Una solución sin inicializar se distingue por tener `score = None`. *(Confirmado en el paquete.)*

### 4.2 Pesos

| ID | Restricción | Nivel | Peso | ¿Configurable? | ¿Multiplicador? |
|---|---|---|---|---|---|
| R001 | Conflicto de salón | hard | 1 | No (constante en el código) | No: 1 por par |
| R002 | Conflicto de docente | hard | 1 | No | No: 1 por par |
| R003 | Sesión fuera de turno | soft | 1 | No | No: 1 por sesión |
| R004 | Duración de sesión inválida | hard | 1 | No | No: 1 por sesión |
| R005 | Docente no disponible | soft | 1 | No | No: 1 por sesión |
| R006 | Máximo 2 horas materia por día | soft | 1 | No | No: 1 por par |
| R007 | Grupo en múltiples salones | soft | 1 | No | No: 1 por par |
| R008 | Distribución de grupos por salón | soft | 1 | No | No: 1 por par |
| R009 | Cambio de salón en sesiones consecutivas | soft | 1 | No | No: 1 por par |

- No hay `ConstraintConfiguration`, `ConstraintWeightOverrides`, `penalize(..., lambda ...)` con peso por coincidencia, `reward()` ni `impact()`. Se verificó con grep en `src/` y `backend/`. *(Confirmado.)*
- **Ninguna penalización se multiplica por horas, minutos ni duraciones.** Una sesión de 2 h fuera de turno cuesta lo mismo que una de 1 h. *(Confirmado.)*
- El código no explica por qué todos los pesos son 1 (P008).

### 4.3 Comparación de soluciones y factibilidad

- **Comparación lexicográfica** (semántica estándar de `HardSoftScore`): primero se compara `hard`; solo si empata, se compara `soft`. Siempre es mejor el valor mayor, es decir, el menos negativo.
- **Factible:** `is_feasible()` devuelve `hard_score >= 0` (`_score.py` L109–110). Como todas las reglas restan, **factible equivale a `hard == 0`**.
- **Nunca hay compensación entre niveles:** ninguna cantidad de puntos soft compensa 1 punto hard.
- **Dentro del nivel soft sí hay compensación total:** como todos los pesos son 1, una violación de R003 vale lo mismo que una de R005, que un par de R007, que un par de R008, etc. El solver es indiferente entre poner una sesión fuera de turno o fuera de la disponibilidad del docente (ejemplo E6).
- Las tres reglas duras también se compensan entre sí dentro del nivel hard (todas valen 1).

### 4.4 Fórmulas cerradas por restricción

Notación: `S` = conjunto de sesiones asignadas; `ts(s)` = franja; `r(s)` = salón; `d(s)` = día; `ov(a, b)` = solape semiabierto.

| ID | Castigo exacto |
|---|---|
| R001 | `Σ_{a<b} [r(a)=r(b) ∧ d(a)=d(b) ∧ ov(a,b)]` (hard) |
| R002 | `Σ_{a<b} [doc(a)=doc(b) ∧ d(a)=d(b) ∧ ov(a,b)]` (hard) |
| R003 | `Σ_s [upper(turno_materia(s)) ≠ upper(turno(ts(s)))]` |
| R004 | `Σ_s [dur(s) ≠ dur(ts(s))]` (hard) |
| R005 | `Σ_{s : ∃ Docente con nombre = doc(s)} [¬contenida(ts(s), disp(doc(s))[d(s)])]` |
| R006 | `Σ_{n,d} ( b_{n,d}(b_{n,d}−1)/2 + a_{n,d}·b_{n,d} )`, donde `a` y `b` son el número de sesiones de 1 h y de 2 h de la materia `n` el día `d` (para duraciones de 1 y 2 h) |
| R007 | `Σ_g ( n_g(n_g−1)/2 − Σ_r c_{g,r}(c_{g,r}−1)/2 )` |
| R008 | `Σ_{d,r} ( S_{d,r}² − Σ_g c_{d,r,g}² ) / 2` |
| R009 | `Σ_{a<b, g(a)=g(b), d(a)=d(b)} [r(a)≠r(b) ∧ (fin(a)=ini(b) ∨ fin(b)=ini(a))]` |

`score.hard = −(R001 + R002 + R004)`; `score.soft = −(R003 + R005 + R006 + R007 + R008 + R009)`.

### 4.5 Ejemplos numéricos verificables

Supuestos de todos los ejemplos: disponibilidad de todos los docentes LUNES–VIERNES 07:00–21:00; materias, grupos y docentes distintos entre sesiones salvo que se indique; turno de la materia igual al de la franja; duración de la sesión igual a la de la franja. Los resultados se obtienen aplicando las fórmulas de §4.4 al código. **No se han ejecutado** (ver §10).

| Ej. | Escenario | Cálculo | Score |
|---|---|---|---|
| E1 | S1 (G1, D1) y S2 (G2, D2), las dos en LUNES 07–08, A-101 | R001 = 1; R008 = 1 | `-1hard/-1soft` |
| E2 | Igual que E1, pero S2 en LUNES 08–09 | R001 = 0 (se tocan, no se solapan); R008 = 1 | `0hard/-1soft` |
| E3 | S1 de 2 h en LUNES 07–09 y S2 de 1 h en 08–09, las dos en A-101 | R001 = 1; R008 = 1 | `-1hard/-1soft` |
| E4 | Mismo docente D1: S1 LUNES 07–08 en A-101 y S2 LUNES 07–08 en B-201 | R002 = 1 | `-1hard/0soft` |
| E5 | Sesión de 1 h en franja de 2 h (07–09) | R004 = 1 | `-1hard/0soft` |
| E6 | Sesión MATUTINO; docente disponible solo 13:00–21:00. Opción A: 15–16 (fuera de turno, disponible). Opción B: 08–09 (en turno, no disponible). Opción C: 13–14 (en turno y disponible) | A: R003 = 1; B: R005 = 1; C: 0 | A = B = `0hard/-1soft`; C = `0hard/0soft` |
| E7 | Materia X, 5 h, bloque 2 → [2, 2, 1], todo el LUNES (07–09, 09–11 y 11–12) en A-101 | R006 = 3 | `0hard/-3soft` |
| E8 | Materia X, 3 h, bloque 1, todo el LUNES (07, 08 y 09 h) | R006 = 0 | `0hard/0soft` |
| E9 | Grupo G con 4 sesiones en 4 días distintos: 3 en A-101 y 1 en B-201 | R007 = 6 − 3 = 3 | `0hard/-3soft` |
| E10 | LUNES, A-101: G1 a las 07, 08 y 09 h; G2 a las 15 y 16 h | R008 = (25 − 9 − 4)/2 = 6 | `0hard/-6soft` |
| E11 | G1: LUNES 07–08 en A-101 y 08–09 en B-201 | R007 = 1; R009 = 1 | `0hard/-2soft` |
| E12 | G1 con dos sesiones simultáneas: LUNES 07–08 en A-101 (D1) y en B-201 (D2) | R007 = 1. **Ninguna regla dura se viola** | `0hard/-1soft` |
| E13 | Comparación de soluciones | `0hard/-1000soft` es mejor que `-1hard/0soft` | — |

### 4.6 Reglas que se compensan entre sí

| Par | Tipo de compensación |
|---|---|
| R003 ↔ R005 | Si el docente no está disponible dentro del turno de la materia, cada sesión paga 1 por una u otra, y el solver es indiferente (E6). Con los datos reales esto ocurre al menos 78 veces (§4.8). |
| R007 ↔ R008 | R007 premia concentrar un grupo en un salón; R008 castiga que varios grupos compartan salón el mismo día. Son coherentes cuando hay salones de sobra y entran en conflicto cuando faltan. |
| R007 ⊇ R009 | Doble penalización del mismo par (E11). |
| R001 ↔ R007/R008 | Cuando un grupo tiene un salón propio, R001 impide que solape sus sesiones. Si se reparte entre salones (lo que cuesta R007), puede tener sesiones simultáneas sin coste duro (E12). |

### 4.7 Explicación del score

`explicar_restricciones_incumplidas()` (`src/solver_runner.py` L30–64; `backend/solver/solver_runner.py` L32–66) crea un `SolutionManager`, llama a `explain()` y devuelve `(nombre_restricción, score_texto)` de cada `ConstraintMatchTotal` cuyo texto no sea `"0hard/0soft"`, `"0"`, `"0soft"` ni `"0hard"`. Solo se usa en la CLI, para imprimir (`src/main.py` L447–453). En la ruta SaaS se importa pero **no se llama**. Es informativa: no cambia la solución. *(Confirmado.)*

### 4.8 Score con los datos reales del repositorio

- **Cota inferior calculada (Inferido; no ejecutado con Timefold).** Se replicaron con un script la normalización de `cargar_datos_json()` y la regla de contención de `_en_rango_disponibilidad`, y se contaron, para cada docente y turno, las franjas de 1 h disponibles dentro del turno frente a las horas asignadas en ese turno. En 13 combinaciones docente–turno faltan franjas:

  | Docente (normalizado) | Turno | Horas requeridas | Franjas de 1 h disponibles en el turno | Déficit |
  |---|---|---|---|---|
  | lopez barrios isai | VESPERTINO | 25 | 0 | 25 |
  | sanchez meza victor gabriel | VESPERTINO | 22 | 10 | 12 |
  | dominguez mimbrera gustavo santos | VESPERTINO | 8 | 0 | 8 |
  | osorio lazo juan roberto | VESPERTINO | 25 | 20 | 5 |
  | figueroa marin israel | VESPERTINO | 4 | 0 | 4 |
  | moreno acosta jaqueline | VESPERTINO | 24 | 20 | 4 |
  | ortiz moreno jonathan alberto | MATUTINO | 16 | 12 | 4 |
  | de jesus mora ana karen | VESPERTINO | 3 | 0 | 3 |
  | lima alarcon antonio sebastian | VESPERTINO | 3 | 0 | 3 |
  | lopez cuenca pedro alberto | VESPERTINO | 23 | 20 | 3 |
  | melendez rivero roel antonio | VESPERTINO | 8 | 5 | 3 |
  | salgado cruz manuel | VESPERTINO | 16 | 13 | 3 |
  | toledo merendiz jose ricardo | MATUTINO | 26 | 25 | 1 |
  | **Total** | | | | **78** |

  En una solución factible (sin solapes de docente, R002 = 0) cada sesión de déficit paga al menos 1 en R003 o en R005. Por tanto, **toda solución factible tiene `soft ≤ −78`**. La cota no tiene por qué ser alcanzable.
- **Score histórico observado:** el pie de `outputs/grupos/horario_1ATM1.pdf` dice `Generado: 28/04/2026 15:12 | Score: 0hard/-365soft`. Ese PDF se generó con una versión de `reportes.py` que **no está en el historial de git** (su diseño no coincide con ninguna versión versionada) y es anterior a la corrección de solapes de `7d1470b`. **No es reproducible ni comparable** con el código actual. Se cita solo como evidencia de que se consiguió `hard = 0` con datos reales.

---

## 5. Variables y decisiones de planificación

### 5.1 Decisiones que toma el solver

| Decisión | Variable | Dominio | Existe |
|---|---|---|---|
| Día + hora de inicio + duración + turno (combinados) | `ClassSession.timeslot` | 130 `Timeslot` | **Sí** |
| Salón | `ClassSession.salon` | todos los `Salon` (CLI: 68) | **Sí** |
| Asignación de docente | — | — | **No**: es un dato de entrada (R015) |
| Asignación de grupo | — | — | **No** |
| Duración de la sesión | — | — | **No**: la fija `_split_sesiones` (R013). La franja debe coincidir (R004) |
| Número de sesiones | — | — | **No** |
| Orden o secuencia de actividades | — | — | **No** hay variables de lista ni encadenadas |
| Recursos adicionales (equipos, capacidad) | — | — | **No** |

### 5.2 Dependencias y combinaciones inválidas

- Una sola variable `timeslot` decide a la vez **día, inicio, fin, turno y duración**. No son variables independientes: la combinación válida viene de la tabla generada (R011, R012).
- Las sesiones de 2 h solo pueden empezar a las {07, 08, 09, 10, 11, 12, 14, 15, 16, 17, 18, 19} h. Las de 1 h, a cualquier hora en punto entre las 07 y las 20 h.
- `salon` es independiente de `timeslot` en el dominio. Solo se acoplan a través de R001, R007, R008 y R009.
- Combinaciones penalizadas en el nivel duro: duración de la franja ≠ duración de la sesión (R004); mismo salón y solape (R001); mismo docente y solape (R002).
- Combinaciones penalizadas en el nivel blando: turno distinto (R003); fuera de disponibilidad (R005); y los pares de R006–R009.

### 5.3 Tamaño del problema con los datos de la CLI (Inferido, calculado)

| Magnitud | Valor |
|---|---|
| Materias (filas válidas de `asignacion.json`) | 225 (0 descartadas) |
| Sesiones (`bloque_hora = 1`) | 946, todas de 1 h |
| Grupos | 39 (máximo 31 h por grupo; mínimo 8 h) |
| Docentes con carga | 44 (máximo 34 h; 27 dan clase en los dos turnos) |
| Franjas | 130 (70 de 1 h, que son las compatibles con R004) |
| Salones | 68 |
| Combinaciones (franja, salón) por sesión | 130 × 68 = 8 840 (4 760 sin violar R004) |
| Horas demandadas por turno | MATUTINO 545 h; VESPERTINO 401 h (capacidad por turno: 68 × 7 × 5 = 2 380) |

---

## 6. Datos de entrada y preprocesamiento

### 6.1 Ruta A (CLI): `cargar_datos_json()` en `src/main.py` L127–240

| Paso | Detalle | Regla |
|---|---|---|
| Origen | `data/asignacion.json` (lista de filas con `GRUPO`, `DOCENTE`, `ASIGNATURA`, `PLAN DE ESTUDIOS`, `PROG. EDUC`, `TURNO`, `HS`, `Nombre`) y `data/disponibilidad_docentes.json` (`{nombre: {Día: [[inicio, fin], ...]}}`). Rutas relativas al directorio de trabajo; si un archivo falta, se usa una lista o diccionario vacío **sin avisar**. | — |
| Filtrado | `int(HS)`; si no se puede convertir o da 0, la fila se descarta. También se descarta si `Nombre` normalizado queda vacío. | R020 |
| Identidad del docente | `_normalizar_texto(Nombre)`: NFD sin diacríticos, minúsculas, espacios colapsados. Se usa para `docente_asignado` **y** para las claves de disponibilidad. Las columnas `DOCENTE` (con prefijo numérico y título) y `PLAN DE ESTUDIOS` no se usan. | R021 |
| Turno | `"MATUTINO"` si `"M"` está en `TURNO.upper()`; en cualquier otro caso `"VESPERTINO"` (también si es nulo o está vacío). | R022 |
| Bloque | `_bloque_hora_sugerido()` devuelve siempre 1. | R023 |
| Programa | `str(item.get("PROG. EDUC", "Otros"))`: un valor nulo se convierte en el texto `"None"` (59 filas). No afecta al score. | R029 |
| Disponibilidad | Día en mayúsculas (`Miercoles` → `MIERCOLES`, `Sabado` → `SABADO`); horas con `_normalizar_hora` (`HH:MM` o `HH:MM:SS` con 2 dígitos de hora → `HH:MM`; `N/A` o formato inválido → bloque descartado). Si un día se queda sin bloques válidos, desaparece. | R024 |
| Valor por defecto | Un docente con carga que no aparece en el archivo, o cuyo diccionario quedó vacío, recibe `_disponibilidad_por_turnos()`: MATUTINO → 07:00–14:00; VESPERTINO → **13:00–21:00**; de lunes a viernes; si no tiene turnos, ambos. | R025 |
| Salones | `_generar_salones()`: A101–A120, B201–B220, C301–C320 y Lab1–Lab8 (68). | R026 |
| Validación informativa | Imprime asignados, disponibles, faltan y extras. **«faltan» siempre vale 0**, porque los valores por defecto se rellenan antes de comparar, y el bucle de L228–236 es código muerto. | R027 |
| Datos de ejemplo | `_ejemplo_datos()` (L243–412) **no se llama** desde ningún sitio. | — |

**Perfil de los datos del repositorio** (Inferido, calculado con un script que replica esta lógica):

- `HS` ∈ {2, 3, 4, 5, 6, 7} (todos enteros en formato float). `TURNO`: M = 116 filas, V = 109.
- 47 docentes en el archivo de disponibilidad; los 44 con carga están todos. 3 no tienen carga: `garza galaz santos`, `hernandez quintero agustin` e `ibarra peregrino felipe de jesus`.
- Se descartan 9 bloques `N/A`: cano hernandez josefa (MARTES y VIERNES), de jesus mora ana karen (VIERNES), ibarra peregrino felipe de jesus (MARTES), lopez barrios isai (JUEVES y VIERNES), ortiz moreno jonathan alberto (MARTES y JUEVES) y salgado cruz manuel (JUEVES). A ningún docente con carga le quedan todos los días vacíos, así que R025 no se activa con estos datos.
- Cada día de cada docente tiene un único bloque. Los rangos más frecuentes son 07:00–16:00, 13:00–22:00 y 07:00–14:00.
- Ningún grupo mezcla turnos.

### 6.2 Ruta B (SaaS): captura e importación hacia Postgres, y de Postgres al solver

**Captura** (Excel o CRUD):

| Origen | Validaciones | Regla |
|---|---|---|
| `importar_catalogo_excel()` (`backend/academico/importador.py`) | Turnos: nombre, inicio y fin obligatorios. Salones: edificio y número obligatorios; tipo ∈ {aula, laboratorio}. Materias: docente, asignatura, grupo, programa y turno obligatorios; `horas` entero > 0; `bloque` ∈ {1, 2} (1 si está vacío); el turno debe existir. Disponibilidad: día ∈ L–V, `inicio < fin` (comparación de texto `HH:MM`). Docentes, programas y grupos se crean al vuelo, buscando el nombre sin distinguir mayúsculas. Si un grupo ya existía, toma el programa y el turno de **la última fila procesada**. `Materia` se actualiza o crea por (institución, grupo, nombre). Los errores se acumulan por fila y no abortan la importación. | R036 |
| API DRF (`backend/academico/serializers.py`) | Disponibilidad: `hora_fin > hora_inicio`. **Materia: no valida `horas_por_semana > 0` ni `bloque_hora ∈ {1, 2}`** (el modelo admite 0). | R037 |
| Frontend (zod) | Materia: `bloque_hora` ∈ {"1", "2"}; `horas` = `^\d+$` (acepta "0"). Franja y turno: `inicio < fin`. | R037 |

**De Postgres al solver** (`resolver_horario_task`, `backend/corridas/tasks.py` L23–137):

| Paso | Detalle | Regla |
|---|---|---|
| Alcance | Solo datos de `corrida.institucion`. | R038 |
| Validaciones (abortan la corrida) | Alguna materia sin docente → `ValueError`. Ninguna materia → `ValueError`. Ningún salón → `ValueError`. La corrida pasa a `error` con el mensaje. | R030–R032 |
| Materias | `nombre`, `grupo.nombre`, `horas_por_semana`, `grupo.programa_educativo.nombre`, `bloque_hora`, `grupo.turno.nombre.upper()` y `docente.nombre`. Orden: `Materia.Meta.ordering = ["grupo", "nombre"]`. | R033 |
| Docentes | Solo los que tienen materias (`id__in`). **No se filtra por `activo`.** Disponibilidad = filas `DisponibilidadDocente` agrupadas por `dia_semana`, en formato `strftime("%H:%M")`. **Sin valor por defecto.** | R034, R035 |
| Salones | Todos los de la institución. **Se ignora `tipo`.** | R035 |

### 6.3 Construcción de los rangos de valores

- **Franjas:** se generan siempre igual con `generar_timeslots()` (R010–R012), en las dos rutas, **sin leer datos**.
- **Salones:** CLI, lista fija (R026); SaaS, tabla `tenants.Salon` filtrada por institución.
- No hay rangos por entidad, filtros de selección ni `CountableValueRange`.

### 6.4 Restricciones que ya vienen en los datos

| Dato | Efecto |
|---|---|
| Asignación materia → docente | Fija qué docente da cada sesión (R015). La carga docente no se optimiza. |
| `horas_por_semana` y `bloque_hora` | Fijan cuántas sesiones hay y cuánto dura cada una (R013). |
| Turno de la materia o grupo | Marca qué franjas se prefieren (R003). |
| Disponibilidad | Marca qué franjas se prefieren para cada docente (R005). |
| Número de salones frente a grupos | Fija si R008 puede valer 0. |
| Nombres de asignatura repetidos entre grupos | Activan R006 entre grupos distintos cuando hay sesiones de 2 h. |

### 6.5 Datos que faltan o son inconsistentes

| Situación | CLI | SaaS |
|---|---|---|
| Docente con carga y sin disponibilidad | Se le asigna la disponibilidad por defecto del turno (R025) | Diccionario vacío: R005 penaliza todas sus sesiones |
| Materia sin docente | No se puede dar (las filas sin `Nombre` se descartan) | La corrida pasa a `error` (R030) |
| `HS` no numérico o 0 | Fila descartada | Excel: error de fila. API: 0 genera 0 sesiones, en silencio |
| `bloque_hora = 0` | No se puede dar (siempre 1) | **Bucle infinito** en `_split_sesiones`; el worker se queda colgado (la tarea Celery no tiene límite de tiempo) |
| `bloque_hora ≥ 3` | No se puede dar | R004 inevitable: infactible |
| Turno con un nombre distinto de MATUTINO/VESPERTINO | No se puede dar (mapeo binario) | R003 inevitable para todo el grupo |
| Bloque de disponibilidad `N/A` o mal formado | Bloque descartado | Excel: error de fila. Modelo: `TimeField` |
| Mismo docente escrito de dos formas | Se unifica si solo difieren acentos, mayúsculas o espacios | Se unifica solo si difieren mayúsculas (al importar); si difieren acentos, son **dos docentes distintos** |
| No hay salones | 68 fijos | La corrida pasa a `error` (R032) |
| Archivo de datos ausente | Se usan listas vacías, sin aviso | — |

### 6.6 Reglas fijas en el código frente a reglas que dependen de la BD

| Fijas en el código | Dependen de datos (BD o JSON) |
|---|---|
| Días de lunes a viernes (R010); ventanas de turno 07–14 y 14–21 (R011); duraciones 1 y 2 h (R012); algoritmo de división (R013); los 9 tipos de restricción y sus pesos (R001–R009); límite de tiempo por defecto de 180 s; catálogo de salones de la CLI (R026); disponibilidad por defecto de la CLI (R025) | Qué docente da cada materia; horas y bloque; turno de cada grupo (por **nombre**); bloques de disponibilidad; catálogo de salones (SaaS); `SOLVER_SEGUNDOS` (variable de entorno) |

---

## 7. Configuración y ciclo de ejecución del solver

### 7.1 `SolverConfig`

`_crear_solver_factory(segundos)` en `src/solver_runner.py` L13–22 (`backend/solver/solver_runner.py` L15–24):

| Parámetro | Valor | Origen | Certeza |
|---|---|---|---|
| `solution_class` | `HorarioUniversidad` | código | Confirmado |
| `entity_class_list` | `[ClassSession]` | código | Confirmado |
| `score_director_factory_config` | `ScoreDirectorFactoryConfig(constraint_provider_function=define_constraints)` | código | Confirmado |
| `termination_config` | `TerminationConfig(spent_limit=Duration(seconds=segundos))` | código | Confirmado |
| `environment_mode` | `PHASE_ASSERT` (valor por defecto; no se fija) | `.venv/Lib/site-packages/timefold/solver/config/_config.py` L193 | Confirmado |
| `random_seed` | `None`, así que se usa la semilla por defecto de Timefold | `_config.py` L194 | Confirmado |
| `move_thread_count` | `NONE` (un hilo; el modo multihilo requiere la edición Enterprise) | `_config.py` L195 y L235–243 | Confirmado |
| Fases (`phase_config_list`) | No se configuran, así que se usan las de por defecto | — | Confirmado (ausencia) |
| XML de configuración | No hay | — | Confirmado |

### 7.2 Heurísticas y algoritmos

- Sin fases configuradas, Timefold crea por defecto una **fase de construcción** y una de **búsqueda local**. *(Inferido; la clase `DefaultSolverFactory` del JAR 1.24.0 contiene `buildConstructionHeuristicPhaseConfigForBasicVariable` y `LocalSearchPhaseConfig`.)*
- Fase de construcción por defecto: tipo `ALLOCATE_ENTITY_FROM_QUEUE`, presente en `DefaultConstructionHeuristicPhaseFactory`. No hay comparadores de dificultad ni de fuerza, así que el orden es el de entrada. *(Inferido.)*
- Búsqueda local por defecto: según la documentación de Timefold, *Late Acceptance* con movimientos `ChangeMove` + `SwapMove` (la clase `DefaultLocalSearchPhaseFactory` hace referencia a `ChangeMoveSelectorConfig`, `SwapMoveSelectorConfig`, `UnionMoveSelectorConfig` y `LATE_ACCEPTANCE`). **PENDIENTE DE CONFIRMACIÓN**: verificarlo en los logs INFO de una ejecución real (P022).
- No hay movimientos personalizados, filtros de selección, *nearby selection*, inicializadores propios, `@PlanningPin` ni `ProblemChange`. *(Confirmado.)*

### 7.3 Criterios de terminación y límites de tiempo

| Ruta | Límite | Fuente |
|---|---|---|
| CLI | 180 s | `src/main.py` L478 |
| SaaS | `settings.SOLVER_SEGUNDOS`, variable de entorno con valor por defecto 180 | `backend/config/settings.py` L125; `backend/.env.example` |
| Valor por defecto de la función | `resolver_horario(..., segundos=10)`; las dos rutas pasan su propio valor | `src/solver_runner.py` L25 |
| Explicación | Usa una factoría con 1 s, pero no resuelve nada | `src/solver_runner.py` L34 |

**El único criterio de parada es el tiempo.** No hay `best_score_limit` ni límites de pasos o de tiempo sin mejora: el solver agota siempre el tiempo aunque encuentre `0hard/0soft`. *(Confirmado: no se configura ningún otro criterio. No se verificó si el framework se detiene antes por algún motivo interno.)*

### 7.4 Hilos y concurrencia

- El solver usa un hilo (`MoveThreadCount.NONE`).
- Worker Celery con `--pool=solo` y colas `solver,celery`: **una corrida a la vez por réplica**, porque JPype/Timefold no es seguro ante `fork` (`backend/Dockerfile.worker` L21–24).
- Las tareas `corridas.tasks.*` se enrutan a la cola `solver` (`backend/config/settings.py` L119–121).

### 7.5 Reproducibilidad

- `PHASE_ASSERT` usa la semilla por defecto y desactiva optimizaciones no deterministas. Dos ejecuciones dan el mismo resultado **salvo cuando se termina por tiempo y difiere la CPU disponible** (docstring de `_config.py` L96–108). Como el proyecto solo termina por tiempo, **el resultado puede cambiar según la máquina y su carga**. *(Confirmado según la documentación del paquete.)*
- El orden de entrada influye en la fase de construcción. Los ids de sesión siguen el orden de las materias: en la CLI, el del JSON; en SaaS, `ORDER BY grupo, nombre`. Las franjas siguen un orden fijo.
- `PHASE_ASSERT` añade comprobaciones entre fases. Su coste en rendimiento no se ha medido (PENDIENTE).

### 7.6 Inicialización, replanificación y warm start

- Todas las sesiones empiezan con `timeslot = None` y `salon = None`. No se aporta solución inicial.
- **No hay warm start:** cada corrida empieza de cero. Las `SesionAsignada` de corridas anteriores no se reutilizan.
- **No hay replanificación** (ni `SolverManager`, ni `ProblemChange`, ni anclaje de asignaciones manuales).

### 7.7 Soluciones incompletas

- `solve()` puede devolver una solución parcialmente inicializada o la original con `score = None` si se termina en plena construcción (docstring de `_solver.py` L82–101).
- CLI: informa «Asignadas X/Y (Z%)» y solo imprime las sesiones asignadas (`src/main.py` L430–445).
- SaaS: guarda solo las sesiones con franja **y** salón (R040), registra `total_sesiones` y `sesiones_asignadas`, y marca la corrida como `lista` igualmente (R041). `score_str = ""` si `score` es `None`.

### 7.8 Errores y estados

```mermaid
stateDiagram-v2
    [*] --> pendiente : POST /api/corridas/
    pendiente --> corriendo : resolver_horario_task inicia
    corriendo --> error : excepcion (validacion, JVM, datos)
    corriendo --> lista : solve termina, sin verificar factibilidad
    lista --> [*]
    error --> [*]
```

- SaaS: `try/except Exception` envuelve todo el proceso; guarda `estado = error`, `mensaje_error` (hasta 2 000 caracteres) y `finalizado_en` (`backend/corridas/tasks.py` L132–137). La tarea no tiene reintentos ni `time_limit`.
- CLI: `main()` captura cualquier excepción e imprime «No se pudo iniciar Timefold. Verifica tener Java (JDK) 17+…» (`src/main.py` L480–485), **también cuando el error es de datos**. El mensaje puede despistar.
- El frontend consulta el estado cada 3 s mientras esté `pendiente` o `corriendo` (`frontend/src/features/corridas/CorridaDetailPage.tsx`).

---

## 8. Reglas externas y comportamientos implícitos

Columna «Destino en la migración»: **CP-SAT** = se reproduce en el modelo; **App** = se queda en la aplicación (pre o post-proceso); **App+CP-SAT** = la aplicación prepara los datos y CP-SAT los consume.

| ID | Regla o comportamiento | Implementación | Efecto en el resultado | Certeza | Destino en la migración |
|---|---|---|---|---|---|
| R020 | Descartar filas con `HS` = 0 o no convertible, o sin nombre de docente | `src/main.py` L141–151 | Quita sesiones del problema | Confirmado | App |
| R021 | Identidad del docente = nombre normalizado (sin acentos, minúsculas, espacios colapsados) | `src/main.py` L24–31, L148, L180 | Une grafías distintas en un solo docente para R002 y R005 | Confirmado | App (debe darse a CP-SAT ya resuelta) |
| R022 | Turno: «M» → MATUTINO; cualquier otro valor → VESPERTINO | `src/main.py` L156–157 | Define `turno_materia` (R003) | Confirmado | App |
| R023 | `bloque_hora = 1` siempre en la CLI | `src/main.py` L34–36, L166 | Todas las sesiones de 1 h; R006 inactiva | Confirmado | App |
| R024 | Normalización de la disponibilidad y descarte de `N/A` | `src/main.py` L12–21, L172–201 | Define la entrada de R005 | Confirmado | App |
| R025 | Disponibilidad por defecto según turno (vespertino desde las 13:00) | `src/main.py` L54–70, L203–207 | Evita penalizaciones de R005 a docentes sin datos | Confirmado | App (decidir si se conserva, P012) |
| R026 | Catálogo fijo de 68 salones | `src/main.py` L39–51, L238 | Define el rango de salones (R017) | Confirmado | App |
| R027 | Validación informativa de docentes («faltan» siempre 0; código muerto) | `src/main.py` L213–236 | Ninguno | Confirmado | App (o eliminar) |
| R029 | `PROG. EDUC` nulo → `"None"` | `src/main.py` L155 | Solo en los PDF | Confirmado | App |
| R030 | Abortar si hay materias sin docente | `backend/corridas/tasks.py` L56–62 | La corrida pasa a `error` | Confirmado | App |
| R031 | Abortar si no hay materias | `backend/corridas/tasks.py` L63–64 | La corrida pasa a `error` | Confirmado | App |
| R032 | Abortar si no hay salones | `backend/corridas/tasks.py` L66–68 | La corrida pasa a `error` | Confirmado | App |
| R033 | Turno = `Grupo.turno.nombre.upper()`; se ignoran las horas de `Turno` | `backend/corridas/tasks.py` L77; `backend/solver/problem_builder.py` L1–10 | R003 depende del nombre del turno | Confirmado | App+CP-SAT |
| R034 | Disponibilidad desde `DisponibilidadDocente`, sin valor por defecto | `backend/corridas/tasks.py` L11–20, L83–90 | R005 penaliza todo a quien no tiene filas | Confirmado | App+CP-SAT |
| R035 | Se ignoran `Docente.activo` y `Salon.tipo` | `backend/corridas/tasks.py` L83–92 | Los docentes inactivos se programan; un laboratorio vale como aula | Confirmado | App (P009, P011) |
| R036 | Validaciones y upsert de la importación Excel (última fila define el grupo; nombres sin distinguir mayúsculas) | `backend/academico/importador.py` L88–263 | Calidad de los datos de entrada | Confirmado | App |
| R037 | Validaciones de API y frontend (la API no valida bloque ni horas) | `backend/academico/serializers.py` L26–31, L68–93; `frontend/src/features/materias/MateriaFormModal.tsx` L11–21; `frontend/src/features/docentes/DisponibilidadEditor.tsx` L23–32; `frontend/src/features/turnos/TurnoFormModal.tsx` L7–16 | Puede dejar entrar `bloque_hora` ∈ {0, ≥3} por API | Confirmado | App (S007) |
| R038 | Aislamiento por institución | `backend/corridas/tasks.py` L52–66 | Una corrida solo ve su institución; no se comparten salones ni docentes entre instituciones | Confirmado | App |
| R040 | Descartar sesiones sin franja o sin salón antes de guardar o reportar | `backend/corridas/tasks.py` L97–99; `src/reportes.py` L35–40; `backend/reportes/pdfs.py` L49–50 | Las sesiones sin asignar desaparecen del resultado | Confirmado | App |
| R041 | `estado = lista` sin comprobar `hard == 0` | `backend/corridas/tasks.py` L125–130 | Se publican horarios infactibles | Confirmado | App (S008) |
| R042 | `SesionAsignada` guarda una foto con nombres, sin FKs, sin turno, duración ni penalizaciones por sesión | `backend/corridas/models.py` L46–80 | Trazabilidad limitada | Confirmado | App |
| R043 | Reemplazar en una transacción las sesiones y los archivos de la corrida | `backend/corridas/tasks.py` L103–123; `backend/reportes/generacion.py` L17 | Idempotencia si se reintenta | Confirmado | App |
| R044 | Explicación por restricción (solo CLI) | `src/solver_runner.py` L30–64; `src/main.py` L447–453 | Informativa | Confirmado | App (reimplementar con el evaluador de §10.6) |
| R045 | Visibilidad por rol: un docente solo ve sus sesiones y su tablero | `backend/corridas/views.py` L42–76 | No cambia el horario | Confirmado | App |
| R046 | PDF: en los tableros, si dos sesiones empiezan a la misma hora y día, la última sobrescribe a la anterior; el rango de horas se calcula según las sesiones | `src/reportes.py` L283–310; `backend/reportes/pdfs.py` L199–269 | Puede **ocultar visualmente** solapes de un grupo (E12) | Confirmado | App |

### 8.1 Reglas documentadas que no están implementadas

| Afirmación documentada | Fuente | Realidad en el código |
|---|---|---|
| Turno como *Hard* | `README.md` L63 | Blanda (R003) |
| Disponibilidad como *Hard* | `README.md` L64 | Blanda (R005) |
| «Penalizar huecos y distribuciones poco compactas por docente» (*Soft*) | `README.md` L66 | **No existe** ninguna restricción de huecos ni de compacidad (S002) |
| «Evitar choques de materias del mismo semestre/grupo» (mejora futura) | `README.md` L70 | No existe (S001) |
| Bug de solape de franjas «pendiente de decidir» | `backend/README.md` L48–62 | **Ya corregido** en `7d1470b` (`_horarios_se_solapan`) |
| Turnos configurables por institución | `backend/tenants/models.py` L23–25 (docstring) | El solver no los lee (R033, S004) |

---

## 9. Matriz de trazabilidad para OR-Tools CP-SAT

### 9.1 Notas de modelado comunes

- **Eje temporal discreto.** Índice global `k = 14·día + (hora − 7)` para las horas 07–20, de 0 a 69. Las franjas válidas por duración salen de R011 y R012 (1 h: 70 inicios; 2 h: 60 inicios, sin empezar a las 13 h ni a las 20 h). Para cada sesión, `start_s ∈` los inicios permitidos para su duración, y su intervalo es `[start_s, start_s + dur_s)`, semiabierto como `_horarios_se_solapan`. Ningún intervalo cruza de un día al siguiente.
- **Variables candidatas.** (a) Booleanas `x[s,k]` (sesión en franja) y `y[s,r]` (sesión en salón), con `ExactlyOne` por sesión (R014). (b) Intervalos: `start_s`, más intervalos opcionales `I[s,r]` con presencia `y[s,r]` para modelar salones. Con 946 sesiones × 70 franjas × 68 salones, un modelo booleano completo `z[s,k,r]` ronda los 4,5 millones de variables, así que **hay que investigar la formulación** (intervalos opcionales por salón o descomposición).
- **Duras estrictas o penalizadas.** Timefold **devuelve la mejor solución infactible** cuando no encuentra una factible. Con `AddNoOverlap` o `AtMostOne` estrictos, CP-SAT devolvería `INFEASIBLE` sin horario. Para equivalencia de factibilidad basta el modelo estricto. Para equivalencia del comportamiento ante datos infactibles hacen falta variables de holgura que cuenten pares en conflicto, minimizadas en el nivel 1.
- **Niveles lexicográficos.** CP-SAT no tiene objetivos lexicográficos nativos. Opciones: (1) dos fases: minimizar `hard`, fijar `hard = óptimo` (o `= 0`), minimizar `soft` con la primera solución como *hint*; (2) un solo objetivo `W·hard + soft` con `W > UB(soft)`, calculando la cota a partir de los datos (p. ej. `Σ_g C(n_g,2)` para R007 y `C(|S|,2)` para R008).
- **Términos cuadráticos.** R006, R007, R008 y R009 cuentan pares. Para reproducirlos con exactitud hacen falta contadores enteros y `AddMultiplicationEquality` (o tablas). Sustituirlos por proxies lineales (p. ej. «número de salones distintos por grupo») **no conserva el score** y se debe marcar como no equivalente.

### 9.2 Matriz

| ID | Regla | Dureza | Implementación actual | Equivalencia CP-SAT (estrategia candidata) | Prioridad | Estado |
|---|---|---|---|---|---|---|
| R001 | Conflicto de salón | Dura (penalización) | `conflicto_salon`: pares con el mismo salón y día que se solapan | Estricto: `AddNoOverlap` sobre los intervalos opcionales `I[s,r]` de cada salón (o `AtMostOne` por salón y hora). Penalizado: un booleano de solape por par candidato (exacto con duraciones mixtas) o `Σ C(k,2)` por (salón, hora) si todas las sesiones son de 1 h. Nivel hard | Alta | Listo para modelar (estricto); el modo penalizado exacto requiere investigar el tamaño |
| R002 | Conflicto de docente | Dura (penalización) | `conflicto_docente`: pares con el mismo `docente_asignado` y día que se solapan | `AddNoOverlap` sobre los intervalos de las sesiones de cada docente (el docente es un dato fijo). Versión penalizada como en R001 | Alta | Listo para modelar |
| R003 | Sesión fuera de turno | Blanda | `turno_incorrecto` | Precalcular `turnoTs(k)`; `p3_s = Σ_{k: turnoTs(k) ≠ turno_s} x[s,k]` (lineal). Peso soft 1 | Media | Listo para modelar; dureza PENDIENTE (P001) |
| R004 | Duración de sesión inválida | Dura (penalización) | `duracion_incorrecta` | Restricción de dominio: solo franjas con `dur(k) = dur_s`. Equivalente cuando `dur_s ∈ {1, 2}`. Con otras duraciones, CP-SAT da dominio vacío (`INFEASIBLE`) y Timefold daba `-n hard`: validar antes (S007) o usar una variable de holgura | Alta | Listo para modelar (con la salvedad indicada) |
| R005 | Docente no disponible | Blanda | `docente_no_disponible` (join por nombre; contención en un solo bloque) | Precalcular `disp(s,k)` con la **misma** regla de contención; `p5_s = Σ_{k: ¬disp(s,k)} x[s,k]`. Sesiones sin `Docente` con ese nombre: no penalizar | Media | Listo para modelar; dureza PENDIENTE (P002) |
| R006 | Máximo 2 horas materia por día | Blanda | `maximo_horas_materia_por_dia` (por nombre y día; suma > 2) | Contadores `a[n,d]` y `b[n,d]` (sesiones de 1 h y 2 h de la materia `n` el día `d`); castigo `b(b−1)/2 + a·b` con `AddMultiplicationEquality`. Agrupar por `nombre_materia` **sin grupo** para ser fiel al código | Baja (inactiva con bloque 1) | Pendiente de confirmación de negocio (P004) |
| R007 | Grupo en múltiples salones | Blanda | `grupo_mismo_salon` (pares de toda la semana) | `c[g,r] = Σ_{s∈g} y[s,r]`; castigo `C(n_g,2) − Σ_r C(c[g,r],2)` (cuadrático, 39 × 68 productos con los datos de la CLI) | Media | Requiere investigación (rendimiento) |
| R008 | Distribución de grupos por salón | Blanda | `distribuir_grupos_en_salones` (pares con el mismo día y salón y grupo distinto) | `c[d,r,g] = Σ_{s∈g} (díaLit[s,d] ∧ y[s,r])` (literales AND, unos 321 000 en la CLI); castigo `(S² − Σ_g c²)/2` | Media | Requiere investigación (tamaño); intención PENDIENTE (P006) |
| R009 | Cambio de salón en sesiones consecutivas | Blanda | `evitar_cambio_salon_consecutivo` | Para cada grupo, día y límite `t` entre horas: `E[g,d,t,r]` (sesiones que terminan en `t` en el salón `r`) y `B[g,d,t,r]` (que empiezan en `t`); castigo `E_tot·B_tot − Σ_r E_r·B_r`. Mantener la doble cuenta con R007 | Baja | Requiere investigación; duplicación PENDIENTE (P007) |
| R010 | Solo de lunes a viernes | Estructural | `DIAS_SEMANA` | Dominio de los inicios (sin días 5 ni 6) | Alta | Listo para modelar |
| R011 | Ventanas 07–14 / 14–21; sin cruzar las 14:00 | Estructural | `TURNOS`, `generar_timeslots` | Tabla de inicios permitidos por duración (`AddAllowedAssignments` o dominio entero con huecos) | Alta | Listo para modelar |
| R012 | Duraciones 1 y 2 h | Estructural | `generar_timeslots` | Implícito en la tabla de franjas | Alta | Listo para modelar |
| R013 | División en sesiones | Estructural | `_split_sesiones` | Preproceso en la app (idéntico). Proteger `bloque_hora = 0` | Alta | Mantener fuera de CP-SAT |
| R014 | Asignación obligatoria | Estructural | `allows_unassigned=False` | `ExactlyOne(x[s,·])` y `ExactlyOne(y[s,·])` | Alta | Listo para modelar |
| R015 | Atributos fijos | Estructural | Campos de `ClassSession` | Datos del modelo (sin variables) | Alta | Listo para modelar |
| R016 | Rango de franjas compartido | Estructural | `ValueRangeProvider` | Dominio `x[s,k]` sobre las 130 franjas (o reducido por R004) | Alta | Listo para modelar |
| R017 | Rango de salones compartido | Estructural | `ValueRangeProvider` | Dominio `y[s,r]` sobre todos los salones, sin filtrar por tipo | Alta | Listo para modelar |
| R020–R029 | Preprocesamiento CLI | Externa | `src/main.py` | Conservar en la app: CP-SAT recibe los datos ya normalizados | Alta | Mantener fuera de CP-SAT |
| R030–R032 | Validaciones previas SaaS | Externa | `tasks.py` | Conservar en la app | Alta | Mantener fuera de CP-SAT |
| R033 | Turno por nombre | Externa, dependiente de datos | `tasks.py` L77 | La app calcula `turno_s`; CP-SAT lo usa en R003 | Alta | Mantener fuera de CP-SAT |
| R034 | Disponibilidad sin valor por defecto | Externa, dependiente de datos | `tasks.py` L11–20 | La app calcula `disp(s,k)` | Alta | Mantener fuera de CP-SAT; decisión PENDIENTE (P012) |
| R035 | Campos ignorados (`activo`, `tipo`) | Externa | `tasks.py` | Ninguna (conservar la omisión) hasta decidir S003/S005 | Media | Pendiente de confirmación de negocio |
| R036–R038 | Importación, validaciones y aislamiento | Externa | `importador.py`, serializers, frontend | Conservar en la app | Media | Mantener fuera de CP-SAT |
| R040 | Descartar sesiones sin asignar | Post | `tasks.py` L97–99 | En CP-SAT toda solución cumple R014; conservar el filtro por seguridad | Media | Mantener fuera de CP-SAT |
| R041 | Corrida `lista` sin comprobar factibilidad | Post | `tasks.py` L125–130 | Conservar o corregir en la app (S008); exponer el estado de CP-SAT (`OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, `UNKNOWN`) | Media | Pendiente de confirmación de negocio (P013) |
| R042–R046 | Persistencia, explicación, visibilidad y PDF | Post | `tasks.py`, `solver_runner.py`, `views.py`, `reportes/` | Conservar en la app; reimplementar la explicación por restricción con el evaluador de referencia (§10.6) | Baja | Mantener fuera de CP-SAT |
| S001 | Conflicto de grupo (no implementada) | — | — | `AddNoOverlap` sobre los intervalos de cada grupo. **No añadir sin confirmación**: cambia la semántica | — | PENDIENTE DE CONFIRMACIÓN |
| S002–S009 | Sugerencias (§11.3) | — | — | Ver §11.3 | — | PENDIENTE DE CONFIRMACIÓN |

---

## 10. Casos de prueba y criterios de equivalencia

### 10.1 Pruebas existentes

**No existe ninguna prueba automatizada.** Se buscaron archivos `*test*`, `conftest.py`, `pytest.ini`, `pyproject.toml` y `setup.cfg`, y los términos `ConstraintVerifier`, `pytest`, `unittest`, `TestCase`, `vitest` y `jest` en `src/`, `backend/` y `frontend/src/`. El `package.json` del frontend no define script de pruebas. El README del backend menciona «Reimportar el mismo archivo actualiza en vez de duplicar (probado)», pero esa prueba no está en el repositorio. *(Confirmado.)*

**Evidencia no automatizada:** los PDF de `outputs/` (43 tableros de docentes, 41 de grupos y 2 tablas). Son de una ejecución del 28/04/2026 con código no versionado (§4.8), así que no sirven como oráculo del código actual.

### 10.2 Pruebas propuestas: reglas individuales

Todas se definen con **asignaciones fijas** que se evalúan con el calculador de score (`SolutionManager.explain/analyze` en Timefold y un evaluador equivalente en CP-SAT), no resolviendo. Supuestos por defecto: los de §4.5. Ids de franja según R012. **Los resultados esperados salen de la lectura del código y no se han ejecutado.**

| Test | Entrada (resumen) | Restricciones verificadas | Coincidencias esperadas | Score esperado | Tipo |
|---|---|---|---|---|---|
| T01 | S1 (G1, D1) y S2 (G2, D2), las dos en LUNES 07–08 (ts 1), A-101 | R001, R008 | R001 = 1; R008 = 1 | `-1hard/-1soft` | Básico |
| T02 | Igual que T01, pero S2 en LUNES 08–09 (ts 2) | R001 (límite) | R001 = 0; R008 = 1 | `0hard/-1soft` | Límite (semiabierto) |
| T03 | S1 de 2 h en ts 8 (07–09) y S2 de 1 h en ts 2 (08–09), las dos en A-101 | R001 (duraciones mixtas) | R001 = 1; R008 = 1 | `-1hard/-1soft` | Regresión de `7d1470b` |
| T04 | D1 en LUNES 07–08 con G1 en A-101 y con G2 en B-201 | R002 | R002 = 1 | `-1hard/0soft` | Básico |
| T05 | Sesión MATUTINO en ts 14 (LUNES 14–15, VESPERTINO) | R003 | R003 = 1 | `0hard/-1soft` | Básico |
| T06 | Sesión de 1 h en ts 8 (2 h) | R004 | R004 = 1 | `-1hard/0soft` | Básico |
| T07a | Disponibilidad LUNES 07:00–09:00; sesión en 08–09 | R005 | 0 | `0hard/0soft` | Límite (contención cerrada) |
| T07b | Igual; sesión en 09–10 | R005 | 1 | `0hard/-1soft` | Básico |
| T07c | Disponibilidad [07–08, 08–09]; sesión de 2 h en 07–09 | R005 | 1 | `0hard/-1soft` | Límite (bloques no fusionados) |
| T07d | Disponibilidad sin la clave LUNES; sesión el LUNES | R005 | 1 | `0hard/-1soft` | Límite |
| T08a | Materia X, 5 h, bloque 2 → [2, 2, 1] en ts 8, 10 y 5 (LUNES 07–09, 09–11 y 11–12), mismo grupo, docente y salón | R006 | R006 = 3 | `0hard/-3soft` | Básico |
| T08b | Materia X, 3 × 1 h, el LUNES a las 07, 08 y 09 h | R006 | 0 | `0hard/0soft` | Límite (1 + 1 no supera 2) |
| T08c | X en G1 de 2 h (LUNES 07–09, A-101, D1) y X en G2 de 1 h (LUNES 10–11, B-201, D2) | R006 entre grupos | R006 = 1 | `0hard/-1soft` | Ambigüedad P004 |
| T09 | G1 con 4 sesiones en 4 días: 3 en A-101 y 1 en B-201; variante 2 + 2 | R007 | 3; variante 4 | `0hard/-3soft`; `0hard/-4soft` | Básico |
| T10 | LUNES, A-101: G1 a las 07, 08 y 09 h; G2 a las 15 y 16 h | R008 | 6 | `0hard/-6soft` | Independencia del horario |
| T11a | G1: LUNES 07–08 en A-101 y 08–09 en B-201 | R007, R009 | R007 = 1; R009 = 1 | `0hard/-2soft` | Duplicación |
| T11b | G1: LUNES 07–08 en A-101 y 09–10 en B-201 | R007, R009 | R007 = 1; R009 = 0 | `0hard/-1soft` | Límite (hueco) |
| T12 | G1 con dos sesiones simultáneas: LUNES 07–08 en A-101 (D1) y en B-201 (D2) | Ausencia de regla de grupo | R007 = 1 | `0hard/-1soft` | Semántica crítica (S001) |
| T13 | E6 con las tres opciones A, B y C | R003 frente a R005 | A: R003 = 1; B: R005 = 1; C: 0 | A = B = `0hard/-1soft`; C = `0hard/0soft` | Compensación |
| T14 | `0hard/-1000soft` frente a `-1hard/0soft` | Orden lexicográfico | — | gana el primero | Comparación |

### 10.3 Pruebas propuestas: preprocesamiento

| Test | Función | Entrada | Esperado (según el código) |
|---|---|---|---|
| P-T01 | `_split_sesiones` | (5, 2), (3, 2), (4, 1), (1, 2), (4, 3), (0, 2) | [2, 2, 1], [2, 1], [1, 1, 1, 1], [1], [3, 1], [] |
| P-T02 | `_split_sesiones` | (3, 0) | No termina (bucle infinito). La prueba debe tener un tiempo máximo |
| P-T03 | `generar_timeslots` | — | 130 franjas; 26 por día; ids 1–7 = LUNES MATUTINO 1 h; ninguna 13:00–15:00 |
| P-T04 | `_normalizar_texto` | `"CANO HERNÁNDEZ JOSEFA "` | `"cano hernandez josefa"` |
| P-T05 | `_normalizar_hora` | `"07:00:00"`, `"N/A"`, `"7:00"` | `"07:00"`, `None`, `None` |
| P-T06 | Mapeo de turno de la CLI | `"M"`, `"V"`, `None`, `""` | MATUTINO, VESPERTINO, VESPERTINO, VESPERTINO |
| P-T07 | `_disponibilidad_por_turnos` | {VESPERTINO}, set() | L–V 13:00–21:00; L–V [07:00–14:00, 13:00–21:00] |
| P-T08 | `cargar_datos_json` con los datos del repositorio | `data/*.json` | 225 materias, 946 sesiones, 47 docentes (44 con carga) |
| P-T09 | `_construir_disponibilidad` (SaaS) | Docente sin filas | `{}` |

### 10.4 Pruebas de inviabilidad

| Test | Entrada | Timefold (esperado según el código) | CP-SAT con duras estrictas |
|---|---|---|---|
| I-01 | Materia de 3 h con `bloque_hora = 3` | R004 inevitable; mejor score `-1hard/…` | Dominio vacío: `INFEASIBLE` |
| I-02 | 1 salón y 71 sesiones de 1 h (solo hay 70 franjas de 1 h) | Al menos un par solapado; mejor hard = −1 | `INFEASIBLE` |
| I-03 | 1 docente con 71 sesiones de 1 h | Mejor hard = −1 (R002) | `INFEASIBLE` |
| I-04 | Grupo cuyo turno se llama «Mañana» (SaaS), n sesiones | R003 = n inevitable (soft) | Factible, soft ≤ −n |
| I-05 | Docente sin disponibilidad (SaaS), n sesiones | R005 = n (soft) | Factible, soft ≤ −n |
| I-06 | Datos reales de la CLI | Factible probable (hay evidencia histórica de `0hard`); soft ≤ −78 | Debe cumplir soft ≤ −78 |

### 10.5 Criterios de equivalencia

**Generar un horario válido no basta para declarar equivalentes los dos motores.** Hay que comprobar cada nivel por separado:

| Nivel | Definición | Cómo se mide | Criterio de aceptación |
|---|---|---|---|
| **Equivalencia de reglas** | Para cualquier asignación completa fija, el número de coincidencias por restricción es el mismo | Evaluar T01–T14, asignaciones aleatorias (p. ej. 1 000 sobre los datos reales) y las soluciones de ambos motores, con `SolutionManager.explain` y con el evaluador de referencia | Igualdad exacta por restricción (R001–R009) |
| **Equivalencia de factibilidad** | Con la misma instancia, los dos motores coinciden en si existe una solución con `hard = 0` | Instancias factibles e infactibles (I-01…I-06) con el mismo presupuesto de tiempo | Timefold no puede demostrar inviabilidad y CP-SAT sí: registrar el estado de CP-SAT y la mejor solución de Timefold, y documentar las divergencias esperadas (I-01…I-03 con duras estrictas) |
| **Equivalencia del score** | La función objetivo de CP-SAT, desglosada por niveles, da el mismo `(hard, soft)` que Timefold para cualquier asignación | Igual que la de reglas, pero sobre el agregado | Igualdad exacta de `hard` y `soft` |
| **Equivalencia de calidad** | Con el mismo tiempo, CP-SAT obtiene un `soft` igual o mejor | N ejecuciones por motor (p. ej. 10), con el mismo hardware y límite (180 s), sobre los datos reales y sobre instancias sintéticas | Mediana del `soft` de CP-SAT ≥ mediana de Timefold. El umbral exacto está PENDIENTE (P025) |
| **Equivalencia de rendimiento** | Tiempo y recursos | Tiempo hasta la primera solución factible, tiempo hasta un score objetivo, memoria, tiempo total con y sin arranque de la JVM | Umbrales PENDIENTES (P025) |

### 10.6 Recomendación: evaluador de score de referencia

Antes de migrar, conviene escribir un **evaluador independiente en Python puro** que reciba una asignación `{sesión: (franja, salón)}` y devuelva las coincidencias por restricción con las fórmulas de §4.4. Ese evaluador:

1. Se valida contra Timefold (`SolutionManager.explain`) con T01–T14 y con asignaciones aleatorias.
2. Se convierte en el oráculo para validar el modelo CP-SAT, comparando su objetivo con el evaluador para la solución que devuelva.
3. Sustituye a `explicar_restricciones_incumplidas` (R044) cuando se retire Timefold.

---

## 11. Riesgos, ambigüedades y preguntas pendientes

### 11.1 Discrepancias entre la documentación y el código

1. `README.md` L60–64 presenta turno y disponibilidad como *Hard*; el código los trata como *Soft* (R003, R005).
2. `README.md` L66 anuncia una penalización de huecos que no existe.
3. `backend/README.md` L48–62 describe como pendiente un bug ya corregido.
4. El nombre de R006 («Máximo 2 horas…») no coincide con su comportamiento.
5. El nombre de R008 («Distribución de grupos…») no describe que se penaliza compartir salón en cualquier momento del día.

### 11.2 Preguntas abiertas (PENDIENTE DE CONFIRMACIÓN)

| ID | Pregunta | Reglas afectadas |
|---|---|---|
| P001 | ¿El turno debe ser duro (README) o blando (código)? | R003 |
| P002 | ¿La disponibilidad del docente debe ser dura o blanda? | R005 |
| P003 | ¿Se debe impedir que un grupo tenga dos sesiones simultáneas? Hoy está permitido sin coste duro | S001, R007 |
| P004 | ¿R006 debe agrupar por (grupo, materia) en lugar de por nombre? ¿Debe limitar las horas totales (p. ej. 3 sesiones de 1 h)? | R006 |
| P005 | ¿El castigo cuadrático por pares de R007 es intencional o se buscaba minimizar el número de salones por grupo? | R007 |
| P006 | ¿R008 debe penalizar que dos grupos compartan salón a horas distintas, incluso uno matutino y otro vespertino? Con pocos salones este castigo domina el score | R008 |
| P007 | ¿Es intencional que R009 duplique la penalización de R007? | R007, R009 |
| P008 | ¿Por qué todos los pesos valen 1? ¿Debe pesar más alguna regla blanda (p. ej. R005 o R003 frente a R008)? | R003–R009 |
| P009 | ¿Los laboratorios (`Salon.tipo`) deben reservarse para ciertas materias? | R017, R035, S003 |
| P010 | ¿Las ventanas de turno deben salir de `tenants.Turno.hora_inicio/hora_fin`? | R011, R033, S004 |
| P011 | ¿Se deben excluir los docentes con `activo = False`? ¿Qué pasa con sus materias? | R035, S005 |
| P012 | En SaaS, ¿un docente sin disponibilidad debe tener una por defecto (como en la CLI) o «no disponible»? | R025, R034 |
| P013 | ¿Una corrida con `hard < 0` debe publicarse como `lista`? | R041, S008 |
| P014 | ¿Es aceptable devolver sesiones sin asignar si el tiempo se agota en plena construcción? | R014, R040 |
| P015 | ¿Los 180 s son un requisito de negocio o un valor arbitrario? | §7.3 |
| P016 | ¿Se debe validar `bloque_hora ∈ {1, 2}` y `horas > 0` en la API? | R013, R037, S007 |
| P017 | ¿La disponibilidad por defecto vespertina de la CLI debe empezar a las 13:00 (hoy) o a las 14:00 (inicio del turno)? | R025 |
| P018 | ¿Se deben fusionar los bloques de disponibilidad contiguos? | R005, S009 |
| P019 | ¿Hay que contemplar sábados? (`SABADO` se normaliza en la CLI, pero no hay franjas) | R010 |
| P020 | ¿Prohibir que una sesión de 2 h cruce las 14:00 es intencional? | R011 |
| P021 | ¿Se permite que un docente dé clase a dos grupos a la vez (clases fusionadas, grupos DUAL)? | R002 |
| P022 | ¿Qué algoritmo de búsqueda local usa realmente Timefold 1.24 por defecto? Confirmarlo en los logs | §7.2 |
| P023 | ¿Se necesita reproducibilidad exacta entre corridas? (Hoy solo se termina por tiempo) | §7.5 |
| P024 | ¿Qué ruta es la referencia para migrar: CLI o SaaS? El solver es idéntico pero el preprocesamiento difiere | §6 |
| P025 | ¿Qué umbrales de calidad y rendimiento debe cumplir CP-SAT? | §10.5 |
| P026 | ¿Cómo debe responder CP-SAT ante datos infactibles: `INFEASIBLE` o la mejor solución infactible (como Timefold)? | R001, R002, R004 |
| P027 | ¿Se deben unificar los docentes cuyo nombre solo difiere en acentos también en SaaS? | R021, R036 |
| P028 | Si las filas de un grupo traen turnos distintos en el Excel, ¿debe ganar la última fila? | R036 |

### 11.3 Reglas sugeridas, no implementadas (todas PENDIENTE DE CONFIRMACIÓN)

| ID | Sugerencia | Motivo |
|---|---|---|
| S001 | Restricción dura de conflicto de grupo (un grupo no puede tener dos sesiones simultáneas) | `README.md` L70; E12/T12 muestran que hoy está permitido |
| S002 | Penalización blanda de huecos o compacidad por docente y por grupo | `README.md` L66 la anuncia |
| S003 | Correspondencia entre materia y tipo de salón (laboratorio) | `Salon.tipo` existe sin uso |
| S004 | Generar las franjas a partir de `tenants.Turno` | Docstring de `backend/solver/problem_builder.py` («brecha #8») |
| S005 | Excluir docentes inactivos o abortar si tienen carga | `Docente.activo` sin uso |
| S006 | R006 por (grupo, materia) y por horas acumuladas | Inconsistencia entre el nombre y el comportamiento |
| S007 | Validar `bloque_hora ∈ {1, 2}` y `horas_por_semana ≥ 1` en el serializer o el modelo | Bucle infinito y casos infactibles |
| S008 | Comprobar `score.is_feasible()` antes de marcar `lista`, o añadir un estado «infactible» | R041 |
| S009 | Fusionar bloques de disponibilidad contiguos antes de evaluar R005 | Bloques contiguos penalizados (T07c) |

### 11.4 Riesgos técnicos de la migración

1. **Tamaño del modelo:** el acoplamiento salón × franja (R001, R008) puede requerir millones de literales en una formulación booleana ingenua.
2. **Términos cuadráticos** (R006–R009): reproducirlos con exactitud cuesta productos enteros, y sustituirlos por proxies rompe la equivalencia del score.
3. **Semántica de las duras:** el modelo estricto de CP-SAT no devuelve un horario cuando los datos son infactibles; Timefold sí.
4. **Lexicografía:** escoger mal `W` en un objetivo ponderado mezcla los niveles.
5. **Reproducibilidad:** Timefold solo termina por tiempo; las comparaciones necesitan varias ejecuciones y hardware fijo.
6. **Dependencia de datos:** R003 y R005 dependen de cadenas de texto (nombre del turno, nombre del docente). Cualquier cambio en la normalización cambia el score.
7. **Bucle infinito con `bloque_hora = 0`:** ocurre antes del solver y afecta a cualquier motor si se conserva `_split_sesiones` sin validar.

---

## 12. Anexo de trazabilidad del código

### 12.1 Referencias por elemento

| Elemento | Archivo | Líneas | Símbolo |
|---|---|---|---|
| Entidad y solución (CLI) | [src/models.py](../src/models.py) | 18–84 | `Docente`, `Salon`, `Materia`, `Timeslot`, `ClassSession`, `HorarioUniversidad` |
| Entidad y solución (SaaS) | [backend/solver/domain.py](../backend/solver/domain.py) | 27–93 | ídem |
| Variables de planificación | [src/models.py](../src/models.py) | 65–66 | `ClassSession.timeslot`, `ClassSession.salon` |
| Proveedores de rango de valores | [src/models.py](../src/models.py) | 72–81 | `HorarioUniversidad.timeslots`, `.salones` |
| Proveedor de restricciones | [src/constraints.py](../src/constraints.py) | 75–87 | `define_constraints` |
| R001 | [src/constraints.py](../src/constraints.py) · [backend/solver/constraints.py](../backend/solver/constraints.py) | 90–107 · 92–109 | `conflicto_salon` |
| R002 | ídem | 110–126 · 112–128 | `conflicto_docente` |
| R003 | ídem | 129–137 · 131–139 | `turno_incorrecto` |
| R004 | ídem | 140–148 · 142–150 | `duracion_incorrecta` |
| R005 | ídem | 151–158 · 153–160 | `docente_no_disponible` |
| R006 | ídem | 161–177 · 163–179 | `maximo_horas_materia_por_dia` |
| R007 | ídem | 180–189 · 182–191 | `grupo_mismo_salon` |
| R008 | ídem | 192–210 · 194–212 | `distribuir_grupos_en_salones` |
| R009 | ídem | 213–230 · 215–232 | `evitar_cambio_salon_consecutivo` |
| Funciones auxiliares | [src/constraints.py](../src/constraints.py) | 14–72 | `TIME_FMT`, `_hora_a_minutos`, `_en_rango_disponibilidad`, `_docente_disponible`, `_horarios_se_solapan`, `_sesiones_consecutivas` |
| R010–R013 | [src/problem_builder.py](../src/problem_builder.py) · [backend/solver/problem_builder.py](../backend/solver/problem_builder.py) | 6–69 · 16–79 | `DIAS_SEMANA`, `TURNOS`, `_split_sesiones`, `generar_timeslots`, `generar_sesiones` |
| Construcción del problema | ídem | 72–82 · 82–92 | `construir_problema` |
| Configuración del solver | [src/solver_runner.py](../src/solver_runner.py) · [backend/solver/solver_runner.py](../backend/solver/solver_runner.py) | 13–27 · 15–29 | `_crear_solver_factory`, `resolver_horario` |
| Explicación del score | ídem | 30–64 · 32–66 | `explicar_restricciones_incumplidas` |
| Preprocesamiento CLI | [src/main.py](../src/main.py) | 12–240 | `_normalizar_hora`, `_normalizar_texto`, `_bloque_hora_sugerido`, `_generar_salones`, `_disponibilidad_por_turnos`, `cargar_datos_json` |
| Orquestación CLI | [src/main.py](../src/main.py) | 419–485 | `imprimir_resultado`, `main` |
| Tarea del solver (SaaS) | [backend/corridas/tasks.py](../backend/corridas/tasks.py) | 11–137 | `_construir_disponibilidad`, `resolver_horario_task` |
| Disparo de la corrida | [backend/corridas/views.py](../backend/corridas/views.py) | 38–40 | `CorridaHorarioViewSet.perform_create` |
| Modelos de corrida | [backend/corridas/models.py](../backend/corridas/models.py) | 5–80 | `CorridaHorario`, `SesionAsignada` |
| Modelos académicos | [backend/academico/models.py](../backend/academico/models.py) | 5–122 | `ProgramaEducativo`, `Docente`, `DisponibilidadDocente`, `Grupo`, `Materia` |
| Modelos de tenant | [backend/tenants/models.py](../backend/tenants/models.py) | 4–66 | `Institucion`, `Turno`, `Salon` |
| Importación Excel | [backend/academico/importador.py](../backend/academico/importador.py) | 22–265 | `importar_catalogo_excel` |
| Plantilla Excel | [backend/academico/plantilla.py](../backend/academico/plantilla.py) | 49–50 | instrucción sobre nombres de turno |
| Serializers | [backend/academico/serializers.py](../backend/academico/serializers.py) | 26–31, 68–93 | `DisponibilidadDocenteSerializer.validate`, `MateriaSerializer` |
| Ajustes del solver | [backend/config/settings.py](../backend/config/settings.py) | 119–125 | `CELERY_TASK_ROUTES`, `SOLVER_SEGUNDOS` |
| Worker | [backend/Dockerfile.worker](../backend/Dockerfile.worker) | 13, 17, 24 | JDK 17, `pip --pre`, `--pool=solo` |
| Versiones | [requirements.txt](../requirements.txt) · [backend/requirements-solver.txt](../backend/requirements-solver.txt) | 1 · 7 | `timefold>=1.15.0` · `timefold==1.24.0b0` |
| Reportes | [src/reportes.py](../src/reportes.py) · [backend/reportes/pdfs.py](../backend/reportes/pdfs.py) · [backend/reportes/generacion.py](../backend/reportes/generacion.py) | — | `_sesiones_asignadas`, `_construir_datos_board`, `generar_archivos_de_corrida` |
| Validaciones del frontend | [frontend/src/features/materias/MateriaFormModal.tsx](../frontend/src/features/materias/MateriaFormModal.tsx) · [frontend/src/features/docentes/DisponibilidadEditor.tsx](../frontend/src/features/docentes/DisponibilidadEditor.tsx) · [frontend/src/features/turnos/TurnoFormModal.tsx](../frontend/src/features/turnos/TurnoFormModal.tsx) | 11–21 · 23–32 · 7–16 | esquemas zod |
| Semántica de `for_each` | [.venv/Lib/site-packages/timefold/solver/score/_constraint_factory.py](../.venv/Lib/site-packages/timefold/solver/score/_constraint_factory.py) | 31–56, 74–85 | `ConstraintFactory.for_each`, `for_each_unique_pair` |
| Valores por defecto de `SolverConfig` | [.venv/Lib/site-packages/timefold/solver/config/_config.py](../.venv/Lib/site-packages/timefold/solver/config/_config.py) | 96–108, 193–195 | `EnvironmentMode.PHASE_ASSERT`, `SolverConfig` |
| `allows_unassigned` | [.venv/Lib/site-packages/timefold/solver/domain/_annotations.py](../.venv/Lib/site-packages/timefold/solver/domain/_annotations.py) | 161–164 | `PlanningVariable.__init__` |
| Contrato de `solve()` | [.venv/Lib/site-packages/timefold/solver/_solver.py](../.venv/Lib/site-packages/timefold/solver/_solver.py) | 82–101 | `Solver.solve` |
| `HardSoftScore` | [.venv/Lib/site-packages/timefold/solver/score/_score.py](../.venv/Lib/site-packages/timefold/solver/score/_score.py) | 79–135 | `HardSoftScore.is_feasible`, `__str__` |
| Datos | [data/asignacion.json](../data/asignacion.json) · [data/disponibilidad_docentes.json](../data/disponibilidad_docentes.json) | — | entrada de la CLI |
| Evidencia histórica | [outputs/grupos/horario_1ATM1.pdf](../outputs/grupos/horario_1ATM1.pdf) | pie | `Score: 0hard/-365soft` (código no versionado) |
| Documentación contrastada | [README.md](../README.md) · [backend/README.md](../backend/README.md) | 60–70 · 48–62 | afirmaciones de §8.1 |

### 12.2 Historial relevante

| Commit | Fecha | Cambio |
|---|---|---|
| `f23d0bb` | 2026-09-08 | «previo a los cambios, solver funcional»: R001 y R002 con `Joiners.equal(timeslot)` (igualdad de objeto). |
| `7d1470b` | 2026-09-09 | Añade `_horarios_se_solapan` y cambia R001 y R002 a join por día + filtro de solape, en `src/` y en la copia nueva de `backend/solver/`. |
| `51e33cc` | HEAD | Estado analizado. Sin cambios en el solver después de `7d1470b`. |

### 12.3 Validación final

| Comprobación | Resultado |
|---|---|
| Todas las restricciones del código están en el documento | ✅ `define_constraints` registra 9 restricciones en las dos copias, y grep encontró exactamente 9 llamadas `.penalize(` por archivo → R001–R009. No hay `.reward(` ni `.impact(`. |
| Pesos y penalizaciones coinciden con el código | ✅ 3 × `ONE_HARD` (R001, R002, R004) y 6 × `ONE_SOFT` (R003, R005–R009), verificado por grep en `src/constraints.py` y `backend/solver/constraints.py`. |
| Copias CLI y SaaS equivalentes | ✅ `diff --strip-trailing-cr`: solo cambian imports y docstrings. |
| Métodos revisados que modifican o validan el horario | ✅ `cargar_datos_json`, `construir_problema`, `generar_timeslots`, `generar_sesiones`, `_split_sesiones`, `resolver_horario`, `explicar_restricciones_incumplidas`, `imprimir_resultado`, `resolver_horario_task`, `_construir_disponibilidad`, `importar_catalogo_excel`, serializers académicos, `perform_create` de corridas y de disponibilidad, `generar_archivos_de_corrida`, `_construir_datos_board` (src y backend) y los esquemas zod del frontend. |
| Shadow variables, listeners, movimientos personalizados, anclaje | ✅ No existen (grep: 0 coincidencias). |
| Rutas citadas existen | ✅ Se comprobó con un script sobre los enlaces del documento (ver la nota de entrega). |
| Pruebas existentes | ✅ No hay ninguna; se documenta la ausencia y se proponen T01–T14, P-T01–P-T09 e I-01–I-06. |
| Reglas pendientes de confirmación identificadas expresamente | ✅ P001–P028 y S001–S009. Las restricciones con intención dudosa (R003, R005, R006, R007, R008, R009) están marcadas en su ficha. |
