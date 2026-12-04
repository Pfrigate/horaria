# Horaria · Backend

API REST multiinstitución para gestionar datos académicos y generar horarios con el motor CP-SAT `horario_cpsat`,
que está en la raíz de este repositorio y se usa sin modificarlo. El backend usa Django 5.2, DRF, SimpleJWT,
PostgreSQL 17, Celery con Redis, y drf-spectacular para la documentación OpenAPI.

Documentación:
- [Análisis del solver](docs/analisis_solver.md)
- [Matriz de correspondencia](docs/matriz_correspondencia.md)
- [Diagrama ER](docs/er.md)
- [Arquitectura](docs/arquitectura.md)

## Puesta en marcha con Docker

```bash
cd backend
cp .env.example .env        # cambie DJANGO_SECRET_KEY, POSTGRES_PASSWORD y DATABASE_URL
docker compose up -d --build
docker compose exec api python manage.py createsuperuser   # SUPERADMIN + acceso a /admin
```

Servicios:

| Servicio | Contenido |
|---|---|
| `api` | gunicorn en :8000. Aplica las migraciones y `seed_license_plans` al arrancar |
| `worker` | Celery prefork |
| `beat` | Expiración de licencias y recuperación de generaciones huérfanas |
| `db` | PostgreSQL 17 |
| `redis` | Redis |

Todos los servicios tienen health checks, volúmenes persistentes (`pgdata`, `redisdata`), reinicio automático y
logs JSON con rotación.

Direcciones:
- API: `http://localhost:8000/api/v1/`
- Swagger: `http://localhost:8000/api/docs/`
- Esquema: `/api/schema/`
- Admin: `/admin/`

Para producción detrás de un proxy HTTPS:
- `DJANGO_SECURE_SSL_REDIRECT=True`
- `DJANGO_ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` y `CORS_ALLOWED_ORIGINS` con sus dominios.

## Desarrollo local (sin Docker)

```bash
cd backend
python -m venv .venv && .venv/Scripts/activate        # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
# .env mínimo:
#   DJANGO_SECRET_KEY=dev
#   DATABASE_URL=sqlite:///db.sqlite3
#   CELERY_TASK_ALWAYS_EAGER=True
#   LOG_FORMAT=plain
python manage.py migrate && python manage.py seed_license_plans
python manage.py runserver
```

`config/settings/base.py` añade la raíz del repositorio a `sys.path` (variable `SOLVER_PATH`) para importar
`horario_cpsat`.

## Pruebas

```bash
cd backend
.venv/Scripts/python -m pytest                     # SQLite: 79 passed, 1 skipped (concurrencia → PostgreSQL)
docker compose exec api pytest                     # PostgreSQL: incluye la prueba de concurrencia
docker compose exec -w /app api pytest -q tests    # pruebas originales del solver, sin cambios
```

## Licencias

`seed_license_plans` crea los planes DEMO, BASIC, PRO y ENTERPRISE.
- Los límites de DEMO salen de argumentos o de variables de entorno: `DEMO_MAX_TEACHERS`, `DEMO_MAX_USERS`, etc.
- El comando no sobrescribe planes existentes, salvo con `--update`.
- `--assign-demo` asigna DEMO a las instituciones que no tienen licencia.
- Los límites se editan en Django Admin. Un límite vacío significa ilimitado.

Al registrarse (`POST /api/v1/auth/register/`) se crean el usuario, la institución, la membresía
INSTITUTION_ADMIN y la licencia DEMO. Al superar un límite, la API responde:

```json
HTTP 403
{"code": "LICENSE_LIMIT_REACHED", "message": "Se alcanzó el límite de docentes permitido por la licencia.",
 "limit": 5, "current": 5, "resource": "teachers"}
```

## Uso de la API

Todas las rutas (excepto registro, login, refresh y health) requieren `Authorization: Bearer <access>`. Si el
usuario pertenece a varias instituciones, también necesitan `X-Institution-ID: <uuid>`.

| Área | Endpoints |
|---|---|
| Auth | `POST auth/register/ · auth/login/ · auth/token/refresh/ · auth/logout/ · auth/change-password/` · `GET auth/me/` |
| Tenancy | `institutions/ · users/ · memberships/ · audit-logs/` |
| Académico | `periods/ · groups/ · subjects/ · teachers/ · classrooms/ · teaching-assignments/ · teacher-availability/ · time-slots/` |
| Configuración | `scheduling/configurations/` |
| Generación | `POST scheduling/generations/` (202) · `GET scheduling/generations/{id}/` · `POST …/{id}/cancel/` |
| Horarios | `schedules/ · {id}/ · {id}/sessions/ · {id}/by-teacher/{id}/ · {id}/by-group/{id}/ · {id}/by-classroom/{id}/ · {id}/publish/ · {id}/archive/ · {id}/export/?fmt=csv\|json` |
| Licencias | `licensing/current/ · usage/ · plans/ · status/` |

Flujo típico:
1. Registro.
2. Alta de periodo, materias (`session_duration` de 1 o 2), docentes, salones (`building` + `code`), grupos
   (`shift`, `educational_program`), asignaciones y disponibilidad.
3. Configuración.
4. `POST scheduling/generations/`.
5. Consultar la generación hasta que pase a `COMPLETED`.
6. Consultar el horario con `schedules/{schedule_id}/…`.

## Comandos de mantenimiento

| Comando | Uso |
|---|---|
| `seed_license_plans [--update] [--assign-demo] [--demo-max-teachers N …]` | Planes iniciales |
| `expire_licenses` | Marca EXPIRED las licencias vencidas. También corre en beat, cada hora |
| `reap_stale_generations` | Recupera generaciones RUNNING huérfanas. También corre en beat, cada 5 min |
