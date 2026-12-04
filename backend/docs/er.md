# Diagrama entidad-relación

Todas las entidades académicas y de horarios tienen `institution_id`. Las FKs entre ellas se validan para que
pertenezcan a la misma institución.

```mermaid
erDiagram
    User ||--o{ InstitutionMembership : "tiene"
    Institution ||--o{ InstitutionMembership : "agrupa"
    Institution ||--|| InstitutionLicense : "licencia vigente"
    LicensePlan ||--o{ InstitutionLicense : "define límites"

    Institution ||--o{ AcademicPeriod : ""
    Institution ||--o{ Subject : ""
    Institution ||--o{ Teacher : ""
    Institution ||--o{ Classroom : ""
    Institution ||--o{ TimeSlot : ""
    AcademicPeriod ||--o{ AcademicGroup : ""
    AcademicPeriod ||--o{ TeachingAssignment : ""
    Teacher ||--o{ TeachingAssignment : "imparte"
    Subject ||--o{ TeachingAssignment : ""
    AcademicGroup ||--o{ TeachingAssignment : ""
    Classroom |o--o{ TeachingAssignment : "preferencia"
    Teacher ||--o{ TeacherAvailability : ""

    AcademicPeriod ||--o{ SchedulingConfiguration : ""
    SchedulingConfiguration ||--o{ ScheduleGeneration : ""
    User |o--o{ ScheduleGeneration : "solicita"
    ScheduleGeneration ||--o| Schedule : "produce"
    Schedule ||--o{ ScheduleSession : ""
    TeachingAssignment ||--o{ ScheduleSession : ""
    Teacher ||--o{ ScheduleSession : ""
    Subject ||--o{ ScheduleSession : ""
    AcademicGroup ||--o{ ScheduleSession : ""
    Classroom ||--o{ ScheduleSession : ""

    Institution |o--o{ AuditLog : ""
    User |o--o{ AuditLog : ""

    User { uuid id email first_name last_name phone bool is_superadmin }
    Institution { uuid id name code legal_name timezone bool is_active }
    InstitutionMembership { uuid id role bool is_active }
    LicensePlan { uuid id code max_teachers max_users max_institutions max_academic_periods max_schedules bool allow_exports bool allow_advanced_constraints bool allow_schedule_generation duration_days bool is_demo }
    InstitutionLicense { uuid id license_key status starts_at expires_at max_teachers_override json metadata }
    AcademicPeriod { uuid id name code start_date end_date }
    AcademicGroup { uuid id code name shift educational_program student_count }
    Subject { uuid id code name hours_per_week session_duration sessions_per_week }
    Teacher { uuid id employee_number first_name last_name max_hours_per_day max_hours_per_week }
    Classroom { uuid id building code name capacity classroom_type }
    TeachingAssignment { uuid id required_hours }
    TeacherAvailability { uuid id weekday start_time end_time availability_type }
    TimeSlot { uuid id weekday start_time end_time }
    SchedulingConfiguration { uuid id name solver_timeout_seconds solver_threads random_seed json hard_constraints_options json soft_constraints_options }
    ScheduleGeneration { uuid id status solver_status score conflict_count execution_time_ms json solver_metadata celery_task_id }
    Schedule { uuid id version status score json schedule_data published_at }
    ScheduleSession { uuid id weekday start_time end_time duration shift solver_timeslot_id }
    AuditLog { uuid id action entity entity_id json changes ip_address created_at }
```

Restricciones destacadas:
- `UniqueConstraint(institution, academic_period) WHERE status IN (PENDING, RUNNING)` en `ScheduleGeneration`:
  solo puede haber una generación en curso por periodo.
- `UniqueConstraint(institution, academic_period, version)` en `Schedule`: el historial de versiones es inmutable.
- `ScheduleSession` usa `PROTECT` hacia las entidades académicas, de modo que un horario histórico nunca pierde
  referencias. Las bajas de entidades son lógicas (`is_active`).
