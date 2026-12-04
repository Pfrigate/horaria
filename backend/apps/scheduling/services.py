"""Casos de uso de generación y publicación de horarios."""

import logging
import time
import uuid

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Max
from django.utils import timezone

from apps.academics.models import AcademicGroup, Classroom, Subject, Teacher
from apps.audit.services import record
from apps.common.exceptions import Conflict
from apps.licensing.services import LicenseValidationService
from apps.scheduling.models import (
    ACTIVE_GENERATION_STATES,
    GenerationStatus,
    Schedule,
    ScheduleGeneration,
    ScheduleSession,
    ScheduleStatus,
)
from apps.scheduling.problem_builder import build_config, build_problem
from integrations.solver import adapter
from integrations.solver.exceptions import SolverValidationError

logger = logging.getLogger("horaria.scheduling")


class GenerationInProgress(Conflict):
    code = "GENERATION_IN_PROGRESS"
    default_message = "Ya hay una generación pendiente o en ejecución para este periodo."


class InvalidGenerationState(Conflict):
    code = "INVALID_GENERATION_STATE"


class ScheduleNotPublishable(Conflict):
    code = "SCHEDULE_NOT_PUBLISHABLE"


# --------------------------------------------------------------------------- generación


def request_generation(*, institution, user, configuration) -> ScheduleGeneration:
    """Valida licencia y concurrencia, crea la generación PENDING y encola la tarea al confirmar."""
    if configuration.institution_id != institution.pk or not configuration.is_active:
        raise Conflict("La configuración no está activa en esta institución.")
    config = build_config(configuration)
    reap_stale_generations(institution=institution, academic_period=configuration.academic_period)
    with transaction.atomic():
        LicenseValidationService.check_feature(institution, "schedule_generation")
        if config.uses_advanced_constraints:
            LicenseValidationService.check_feature(institution, "advanced_constraints")
        LicenseValidationService.check_limit(institution, "schedules")  # bloquea la licencia: serializa
        task_id = str(uuid.uuid4())
        try:
            with transaction.atomic():
                generation = ScheduleGeneration.objects.create(
                    institution=institution,
                    academic_period=configuration.academic_period,
                    configuration=configuration,
                    requested_by=user,
                    celery_task_id=task_id,
                    solver_metadata={"config": {**configuration.hard_constraints_options,
                                                "timeout_seconds": config.timeout_seconds,
                                                "threads": config.threads, "seed": config.seed}},
                )
        except IntegrityError as exc:
            raise GenerationInProgress() from exc
        record("GENERATION_REQUESTED", entity="ScheduleGeneration", entity_id=generation.pk, user=user,
               institution=institution, changes={"configuration": str(configuration.pk)})
        transaction.on_commit(lambda: enqueue(generation, task_id, config.timeout_seconds))
    return generation


def enqueue(generation, task_id, timeout_seconds):
    from apps.scheduling.tasks import run_generation

    margin = settings.HORARIA["GENERATION_TIME_LIMIT_MARGIN"]
    run_generation.apply_async(args=[str(generation.pk)], task_id=task_id,
                               time_limit=int(timeout_seconds) + margin)


def execute_generation(generation_id: str):
    """Cuerpo de la tarea Celery. Nunca deja la generación en RUNNING si hay una excepción Python."""
    with transaction.atomic():
        gen = ScheduleGeneration.objects.select_for_update().select_related("configuration").get(pk=generation_id)
        if gen.status != GenerationStatus.PENDING:
            logger.info("generation.skip", extra={"generation": generation_id, "status": gen.status})
            return
        gen.status = GenerationStatus.RUNNING
        gen.started_at = timezone.now()
        gen.save(update_fields=["status", "started_at", "updated_at"])

    t0 = time.perf_counter()
    try:
        problem = build_problem(gen.institution, gen.academic_period, gen.configuration)
        result = adapter.run(problem)
    except SolverValidationError as exc:
        _finish(gen, t0, GenerationStatus.FAILED, error_message=f"Datos no válidos para el motor: {exc}",
                metadata={"validation": exc.report.as_dict()})
        return
    except Exception as exc:  # noqa: BLE001
        logger.exception("generation.error", extra={"generation": generation_id})
        _finish(gen, t0, GenerationStatus.FAILED, error_message=f"{type(exc).__name__}: {exc}")
        return
    _persist_result(gen, result, t0)


def _finish(gen, t0, status, *, error_message="", metadata=None):
    with transaction.atomic():
        gen = ScheduleGeneration.objects.select_for_update().get(pk=gen.pk)
        if gen.status == GenerationStatus.CANCELLED:
            return
        gen.status = status
        gen.error_message = error_message
        gen.finished_at = timezone.now()
        gen.execution_time_ms = int((time.perf_counter() - t0) * 1000)
        gen.solver_metadata = {**gen.solver_metadata, **(metadata or {})}
        gen.save()
        record("GENERATION_FINISHED", entity="ScheduleGeneration", entity_id=gen.pk, institution=gen.institution,
               changes={"status": status, "error": error_message[:500]})


def _labels(institution, result):
    def names(model, ids, fmt):
        return {str(o.pk): fmt(o) for o in model.objects.filter(institution=institution, pk__in=ids)}

    s = result.sessions
    return {
        "teachers": names(Teacher, {x.teacher_id for x in s}, lambda o: o.full_name),
        "subjects": names(Subject, {x.subject_id for x in s}, lambda o: o.name),
        "groups": names(AcademicGroup, {x.group_id for x in s}, lambda o: o.code),
        "classrooms": names(Classroom, {x.classroom_id for x in s}, str),
    }


def _persist_result(gen, result, t0):
    with transaction.atomic():
        gen = ScheduleGeneration.objects.select_for_update().get(pk=gen.pk)
        if gen.status == GenerationStatus.CANCELLED:
            logger.info("generation.discarded_after_cancel", extra={"generation": str(gen.pk)})
            return
        metadata = {
            **gen.solver_metadata,
            "message": result.message,
            "lower_bound_soft": result.lower_bound_soft,
            "hard_score": result.hard_score,
            "soft_score": result.soft_score,
            "breakdown": result.breakdown,
            "explanation": result.explanation,
            "phases": result.phases,
            "solver_warnings": result.warnings,
            "validation_warnings": result.validation_warnings,
            "solver_seconds": result.seconds,
            "session_count": len(result.sessions),
        }
        if result.has_schedule:
            version = (
                Schedule.objects.filter(institution=gen.institution, academic_period=gen.academic_period)
                .aggregate(m=Max("version"))["m"] or 0
            ) + 1
            schedule = Schedule.objects.create(
                institution=gen.institution,
                academic_period=gen.academic_period,
                generation=gen,
                name=f"{gen.academic_period.name} · v{version}",
                version=version,
                score=result.score or "",
                created_by=gen.requested_by,
                schedule_data={
                    "solver_status": result.status,
                    "score": result.score,
                    "breakdown": result.breakdown,
                    "labels": _labels(gen.institution, result),
                    "sessions": [
                        {"assignment": x.assignment_id, "teacher": x.teacher_id, "subject": x.subject_id,
                         "group": x.group_id, "classroom": x.classroom_id, "weekday": x.weekday,
                         "start": x.start.strftime("%H:%M"), "end": x.end.strftime("%H:%M"),
                         "duration": x.duration, "timeslot_id": x.timeslot_id}
                        for x in result.sessions
                    ],
                },
            )
            ScheduleSession.objects.bulk_create(
                ScheduleSession(
                    schedule=schedule,
                    teaching_assignment_id=x.assignment_id,
                    teacher_id=x.teacher_id,
                    subject_id=x.subject_id,
                    academic_group_id=x.group_id,
                    classroom_id=x.classroom_id,
                    weekday=x.weekday,
                    start_time=x.start,
                    end_time=x.end,
                    duration=x.duration,
                    solver_timeslot_id=x.timeslot_id,
                    shift=x.shift,
                )
                for x in result.sessions
            )
            metadata["schedule_id"] = str(schedule.pk)
        gen.status = GenerationStatus.COMPLETED
        gen.solver_status = result.status
        gen.score = result.score or ""
        gen.conflict_count = result.conflict_count
        gen.finished_at = timezone.now()
        gen.execution_time_ms = int((time.perf_counter() - t0) * 1000)
        gen.solver_metadata = metadata
        gen.save()
        record("GENERATION_FINISHED", entity="ScheduleGeneration", entity_id=gen.pk, institution=gen.institution,
               changes={"status": gen.status, "solver_status": result.status, "score": result.score})


def cancel_generation(generation, *, user) -> ScheduleGeneration:
    """PENDING: se revoca antes de empezar. RUNNING: se termina el proceso del worker (SIGTERM) y,
    si el motor llegase a terminar igualmente, su resultado se descarta."""
    with transaction.atomic():
        gen = ScheduleGeneration.objects.select_for_update().get(pk=generation.pk)
        if gen.status not in ACTIVE_GENERATION_STATES:
            raise InvalidGenerationState(f"No se puede cancelar una generación en estado {gen.status}.")
        was_running = gen.status == GenerationStatus.RUNNING
        gen.status = GenerationStatus.CANCELLED
        gen.finished_at = timezone.now()
        gen.save(update_fields=["status", "finished_at", "updated_at"])
        record("GENERATION_CANCELLED", entity="ScheduleGeneration", entity_id=gen.pk, user=user,
               institution=gen.institution, changes={"was_running": was_running})
        if gen.celery_task_id:
            transaction.on_commit(lambda: _revoke(gen.celery_task_id, terminate=was_running))
    return gen


def _revoke(task_id, *, terminate):
    from config.celery import app

    try:
        app.control.revoke(task_id, terminate=terminate, signal="SIGTERM")
    except Exception:  # broker no disponible: la generación ya está CANCELLED y el resultado se descarta
        logger.warning("generation.revoke_failed", extra={"task_id": task_id}, exc_info=True)


# --------------------------------------------------------------------------- publicación


def publish_schedule(schedule, *, user) -> Schedule:
    gen = schedule.generation
    hard = (gen.solver_metadata or {}).get("hard_score")
    if hard is not None and hard < 0:
        raise ScheduleNotPublishable("No se puede publicar un horario con restricciones duras incumplidas.")
    if schedule.status == ScheduleStatus.ARCHIVED:
        raise ScheduleNotPublishable("El horario está archivado.")
    with transaction.atomic():
        previous = Schedule.objects.select_for_update().filter(
            institution=schedule.institution, academic_period=schedule.academic_period, status=ScheduleStatus.PUBLISHED
        ).exclude(pk=schedule.pk)
        prev_ids = [str(p.pk) for p in previous]
        previous.update(status=ScheduleStatus.ARCHIVED, updated_at=timezone.now())
        schedule.status = ScheduleStatus.PUBLISHED
        schedule.published_at = timezone.now()
        schedule.save(update_fields=["status", "published_at", "updated_at"])
        record("SCHEDULE_PUBLISHED", entity="Schedule", entity_id=schedule.pk, user=user,
               institution=schedule.institution, changes={"version": schedule.version, "archived": prev_ids})
    return schedule


def archive_schedule(schedule, *, user) -> Schedule:
    schedule.status = ScheduleStatus.ARCHIVED
    schedule.save(update_fields=["status", "updated_at"])
    return schedule


def reap_stale_generations(*, institution=None, academic_period=None) -> int:
    """Marca FAILED las generaciones RUNNING cuyo worker murió (p. ej. por time_limit u OOM).

    Una generación RUNNING que supera timeout + 2×margen ya no puede seguir viva en Celery."""
    from datetime import timedelta

    margin = settings.HORARIA["GENERATION_TIME_LIMIT_MARGIN"]
    qs = ScheduleGeneration.objects.filter(status=GenerationStatus.RUNNING).select_related("configuration")
    if institution is not None:
        qs = qs.filter(institution=institution)
    if academic_period is not None:
        qs = qs.filter(academic_period=academic_period)
    now = timezone.now()
    n = 0
    for gen in qs:
        limit = timedelta(seconds=gen.configuration.solver_timeout_seconds + 2 * margin)
        if gen.started_at and now - gen.started_at > limit:
            ScheduleGeneration.objects.filter(pk=gen.pk, status=GenerationStatus.RUNNING).update(
                status=GenerationStatus.FAILED,
                finished_at=now,
                error_message="El proceso del worker terminó sin reportar resultado (tiempo límite o caída).",
                updated_at=now,
            )
            n += 1
    return n
