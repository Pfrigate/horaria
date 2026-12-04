# Arquitectura

```
backend/
  config/                 settings (base/development/production/test), urls, celery, wsgi
  apps/common/            modelos base (UUID, timestamps), tenancy, permisos por rol, errores, logging JSON
  apps/accounts/          User (email), registro, JWT, logout, cambio de contraseña
  apps/institutions/      Institution, InstitutionMembership, /institutions /users /memberships
  apps/licensing/         LicensePlan, InstitutionLicense, LicenseValidationService, registro de recursos
  apps/academics/         periodos, grupos, materias, docentes, salones, asignaciones, franjas
  apps/availability/      TeacherAvailability
  apps/scheduling/        configuración, generaciones, horarios, sesiones, servicios, tareas Celery
  apps/audit/             AuditLog, middleware de contexto, señales
  integrations/solver/    dto, options, mapper, validator, adapter, result_parser, exceptions (sin Django)
```

## Desacoplamiento

- **Motor de optimización.** Solo `integrations/solver` importa `horario_cpsat`, y lo hace únicamente a través de
  su API pública. Esta capa no importa Django: recibe y devuelve DTOs. La única consulta ORM para el solver está
  en `apps/scheduling/problem_builder.py`.
- **Licenciamiento.** No importa modelos de dominio. Cada app registra en `AppConfig.ready()` los recursos que
  limita (`register_resource("teachers", plan_field="max_teachers", counter=...)`). Así se pueden añadir límites
  nuevos sin tocar `licensing`.
- **Dominio académico.** No conoce licencias más allá de `LicensedResourceMixin` en dos viewsets.
- **Vistas.** Solo orquestan. La lógica está en `services.py`, en `LicenseValidationService` y en el adapter.

## Multiinstitución

1. `TenantContextMixin.check_permissions` resuelve la institución tras la autenticación JWT:
   - Con la cabecera `X-Institution-ID`, se valida contra las membresías activas del usuario.
   - Sin cabecera y con una sola membresía, se usa esa.
   - En cualquier otro caso devuelve `400 INSTITUTION_REQUIRED` o `403 INSTITUTION_ACCESS_DENIED`.
2. `TenantScopedViewSet.get_queryset()` filtra siempre por `request.institution`. Un identificador ajeno
   devuelve 404.
3. `InstitutionScopedSerializer` restringe el queryset de cada FK a la institución activa.
4. `InstitutionRolePermission` aplica la jerarquía VIEWER < COORDINATOR < INSTITUTION_ADMIN. SUPERADMIN es
   `User.is_superadmin`: tiene acceso global, pero debe indicar la institución de forma explícita.

| Recurso | Lectura | Escritura |
|---|---|---|
| Académico, disponibilidad, configuraciones, generaciones | VIEWER | COORDINATOR |
| Horarios (publicar/archivar) | VIEWER | COORDINATOR |
| Usuarios, membresías, auditoría | INSTITUTION_ADMIN | INSTITUTION_ADMIN |
| Institución (editar) | miembro | INSTITUTION_ADMIN |
| Institución (desactivar) | — | SUPERADMIN |

## Licencias

- **Límites atómicos.** `license_guard(inst, recurso)` abre una transacción y bloquea la fila de
  `InstitutionLicense` con `SELECT … FOR UPDATE`. Después cuenta los registros activos y, si queda cupo, crea el
  registro dentro de la misma transacción. Las altas concurrentes de la misma institución quedan serializadas.
  Lo cubre la prueba `test_concurrent_creations_cannot_exceed_limit` con PostgreSQL.
- **Qué cuenta.** Docentes y periodos activos, membresías activas, y horarios no archivados más generaciones en
  curso.
- **Reactivaciones.** Pasar `is_active` a `true` consume cupo, igual que un alta.
- **Licencia no vigente** (expirada, suspendida o revocada). Se bloquean las operaciones protegidas: altas
  limitadas, generación y exportación. Las lecturas nunca se bloquean.
- **Cambio de plan.** `change_plan()` cambia el plan, conserva todos los datos y deja un registro de auditoría.
  Si el nuevo plan tiene límites más bajos, solo se bloquean las altas nuevas.
- **Funcionalidades por plan.** `schedule_generation`, `exports` y `advanced_constraints`. Las restricciones
  avanzadas son cualquier opción de `Reglas` activada o `modo_duras=penalizado`.

## Generación asíncrona

```
POST /scheduling/generations/
  └─ request_generation(): licencia (feature + límite, con bloqueo) → ScheduleGeneration PENDING
       └─ on_commit → run_generation.apply_async(task_id, time_limit = timeout + margen)
Celery worker: execute_generation()
  PENDING→RUNNING → build_problem (ORM→DTO) → adapter.run (validar, mapear, construir_problema,
  resolver_horario, parsear) → si no está CANCELLED: Schedule v(n+1) + ScheduleSession → COMPLETED
```

- `status` registra el procesamiento: PENDING, RUNNING, COMPLETED, FAILED o CANCELLED.
- `solver_status` guarda el estado matemático del motor sin traducir.
- INFACTIBLE y SIN_SOLUCION terminan en COMPLETED, sin horario.
- MEJOR_INFACTIBLE produce un horario que no se puede publicar.
- FAILED se reserva para datos inválidos (diagnóstico en `solver_metadata.validation`) y excepciones.

### Concurrencia
Solo puede haber una generación PENDING o RUNNING por institución y periodo, garantizado por un índice único
parcial; un segundo intento devuelve `409 GENERATION_IN_PROGRESS`. Las generaciones RUNNING huérfanas (worker
muerto) pasan a FAILED con `reap_stale_generations` (Celery beat, cada 5 min). También se revisan antes de cada
solicitud.

### Cancelación y sus limitaciones
- **Generación PENDING.** Se marca CANCELLED y se revoca la tarea. Si el worker llega a recogerla, la ignora.
- **Generación RUNNING.** Se marca CANCELLED y se envía `revoke(terminate=True, signal=SIGTERM)`. CP-SAT es
  código nativo y no admite interrupción cooperativa desde fuera de `resolver_horario`, así que la única forma de
  detenerlo es terminar el proceso hijo del worker. El pool prefork lo reemplaza automáticamente.
- **El motor termina pese a la cancelación.** Su resultado se descarta: no se crea `Schedule`.
- **Limitaciones.**
  - Con `--pool solo` o `threads`, o con workers en Windows, `terminate` no funciona. El motor sigue hasta su
    `solver_timeout_seconds` y solo se descarta el resultado.
  - Si el broker no está disponible, la revocación se registra como aviso. La generación queda CANCELLED de todas
    formas.

## Auditoría

`AuditLog` se escribe de dos formas:
- **Señales `pre_save`/`post_save`/`post_delete`** de los modelos de negocio. Guardan las diferencias de campos y
  distinguen CREATE, UPDATE, ACTIVATE/DEACTIVATE y DELETE.
- **Servicios**, para LOGIN, LOGIN_FAILED, LOGOUT, PASSWORD_CHANGE, GENERATION_REQUESTED, GENERATION_FINISHED,
  GENERATION_CANCELLED, SCHEDULE_PUBLISHED y LICENSE_PLAN_CHANGED.

El usuario, la institución y la IP se toman de la petición en curso (`AuditContextMiddleware`). Nunca se guardan
`password` ni `license_key`, y `scrub()` enmascara las claves sensibles. Los logs son JSON y `SanitizeFilter`
elimina tokens Bearer.
