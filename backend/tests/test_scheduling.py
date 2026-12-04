import datetime as dt
from datetime import timedelta

import pytest
from django.utils import timezone
from horario_cpsat.dominio import split_sesiones

from apps.audit.models import AuditLog
from apps.scheduling.models import GenerationStatus, Schedule, ScheduleGeneration, ScheduleSession
from apps.scheduling.services import reap_stale_generations
from tests.conftest import create_academic_data

pytestmark = [pytest.mark.django_db]


@pytest.fixture
def run(django_capture_on_commit_callbacks):
    """POST de generación ejecutando la tarea Celery (modo eager) al confirmar la transacción."""

    def _run(client, config):
        with django_capture_on_commit_callbacks(execute=True):
            r = client.post("/api/v1/scheduling/generations/", {"configuration": str(config.pk)}, format="json")
        return r

    return _run


@pytest.mark.solver
def test_generation_end_to_end(tenant, run):
    d = create_academic_data(tenant.inst)
    r = run(tenant.as_coord, d["config"])
    assert r.status_code == 202, r.content
    assert r.data["status"] == "PENDING"
    gen = tenant.as_viewer.get(f"/api/v1/scheduling/generations/{r.data['id']}/").data
    assert gen["status"] == "COMPLETED", gen["error_message"]
    assert gen["solver_status"] in ("OPTIMO", "FACTIBLE")
    assert gen["score"].startswith("0hard/") and gen["conflict_count"] == 0
    assert gen["execution_time_ms"] > 0 and gen["started_at"] and gen["finished_at"]
    assert set(gen["solver_metadata"]["breakdown"]) >= {"R001", "R009"}

    schedule = Schedule.objects.get(pk=gen["schedule_id"])
    expected = sum(len(split_sesiones(a.required_hours, a.subject.session_duration)) for a in d["assignments"])
    assert schedule.sessions.count() == expected
    assert schedule.version == 1 and schedule.score == gen["score"]
    assert len(schedule.schedule_data["sessions"]) == expected
    assert schedule.schedule_data["labels"]["groups"][str(d["groups"][0].pk)] == "G1"

    s = tenant.as_viewer.get(f"/api/v1/schedules/{schedule.pk}/sessions/").data
    assert s["count"] == expected
    t0 = d["teachers"][0]
    by_t = tenant.as_viewer.get(f"/api/v1/schedules/{schedule.pk}/by-teacher/{t0.pk}/").data
    assert by_t["count"] == ScheduleSession.objects.filter(schedule=schedule, teacher=t0).count() > 0
    assert all(x["teacher"] == t0.pk for x in by_t["results"])
    g0 = d["groups"][0]
    by_g = tenant.as_viewer.get(f"/api/v1/schedules/{schedule.pk}/by-group/{g0.pk}/").data
    assert by_g["count"] > 0 and all(x["academic_group"] == g0.pk for x in by_g["results"])
    room = ScheduleSession.objects.filter(schedule=schedule).first().classroom
    by_c = tenant.as_viewer.get(f"/api/v1/schedules/{schedule.pk}/by-classroom/{room.pk}/").data
    assert by_c["count"] > 0
    subj = d["subjects"][0]
    assert tenant.as_viewer.get(f"/api/v1/schedules/{schedule.pk}/sessions/?subject={subj.pk}").data["count"] > 0
    assert tenant.as_viewer.get(f"/api/v1/schedules/?academic_period={d['period'].pk}").data["count"] == 1

    # sin choques de docente: comprobación independiente del motor
    by_teacher_day = {}
    for x in ScheduleSession.objects.filter(schedule=schedule):
        for y in by_teacher_day.get((x.teacher_id, x.weekday), []):
            assert x.end_time <= y.start_time or y.end_time <= x.start_time
        by_teacher_day.setdefault((x.teacher_id, x.weekday), []).append(x)

    # nueva generación = nueva versión; la anterior se conserva
    r2 = run(tenant.as_coord, d["config"])
    assert r2.status_code == 202
    assert sorted(Schedule.objects.filter(institution=tenant.inst).values_list("version", flat=True)) == [1, 2]
    assert ScheduleSession.objects.filter(schedule=schedule).count() == expected

    actions = set(AuditLog.objects.filter(institution=tenant.inst).values_list("action", flat=True))
    assert {"GENERATION_REQUESTED", "GENERATION_FINISHED"} <= actions


def test_schedule_isolation(tenant, other_tenant, run):
    d = create_academic_data(tenant.inst)
    run(tenant.as_coord, d["config"])
    sched = Schedule.objects.get(institution=tenant.inst)
    assert other_tenant.as_admin.get(f"/api/v1/schedules/{sched.pk}/").status_code == 404
    assert other_tenant.as_admin.get(f"/api/v1/schedules/{sched.pk}/sessions/").status_code == 404
    gen = ScheduleGeneration.objects.get(institution=tenant.inst)
    assert other_tenant.as_admin.post(f"/api/v1/scheduling/generations/{gen.pk}/cancel/").status_code == 404
    # tampoco puede usar la configuración ajena
    r = other_tenant.as_coord.post("/api/v1/scheduling/generations/", {"configuration": str(d["config"].pk)},
                                   format="json")
    assert r.status_code == 400
    # ni consultar un docente ajeno dentro de su propio horario
    d2 = create_academic_data(other_tenant.inst)
    run(other_tenant.as_coord, d2["config"])
    s2 = Schedule.objects.get(institution=other_tenant.inst)
    t_foreign = d["teachers"][0]
    assert other_tenant.as_admin.get(f"/api/v1/schedules/{s2.pk}/by-teacher/{t_foreign.pk}/").status_code == 404


def test_viewer_cannot_generate(tenant):
    d = create_academic_data(tenant.inst)
    r = tenant.as_viewer.post("/api/v1/scheduling/generations/", {"configuration": str(d["config"].pk)},
                              format="json")
    assert r.status_code == 403


def test_concurrent_generation_same_period_is_rejected(tenant):
    d = create_academic_data(tenant.inst)
    ScheduleGeneration.objects.create(institution=tenant.inst, academic_period=d["period"], configuration=d["config"],
                                      status=GenerationStatus.RUNNING, started_at=timezone.now())
    r = tenant.as_coord.post("/api/v1/scheduling/generations/", {"configuration": str(d["config"].pk)}, format="json")
    assert r.status_code == 409 and r.json()["code"] == "GENERATION_IN_PROGRESS"


def test_stale_running_generation_is_reaped(tenant, run):
    d = create_academic_data(tenant.inst)
    stale = ScheduleGeneration.objects.create(
        institution=tenant.inst, academic_period=d["period"], configuration=d["config"],
        status=GenerationStatus.RUNNING, started_at=timezone.now() - timedelta(hours=3))
    assert reap_stale_generations() == 1
    stale.refresh_from_db()
    assert stale.status == GenerationStatus.FAILED
    assert run(tenant.as_coord, d["config"]).status_code == 202


def test_cancel_pending_generation(tenant):
    d = create_academic_data(tenant.inst)
    r = tenant.as_coord.post("/api/v1/scheduling/generations/", {"configuration": str(d["config"].pk)},
                             format="json")  # sin ejecutar on_commit: queda PENDING
    gid = r.data["id"]
    r = tenant.as_coord.post(f"/api/v1/scheduling/generations/{gid}/cancel/")
    assert r.status_code == 200 and r.data["status"] == "CANCELLED"
    # si la tarea llega a ejecutarse después, no hace nada
    from apps.scheduling.services import execute_generation

    execute_generation(gid)
    assert ScheduleGeneration.objects.get(pk=gid).status == GenerationStatus.CANCELLED
    assert not Schedule.objects.exists()
    r = tenant.as_coord.post(f"/api/v1/scheduling/generations/{gid}/cancel/")
    assert r.status_code == 409 and r.json()["code"] == "INVALID_GENERATION_STATE"


def test_result_discarded_when_cancelled_while_running(tenant, run, monkeypatch):
    from apps.scheduling import services
    from integrations.solver import adapter

    real_run = adapter.run

    def run_and_cancel(problem, **kw):
        ScheduleGeneration.objects.update(status=GenerationStatus.CANCELLED)  # cancelación concurrente
        return real_run(problem, **kw)

    monkeypatch.setattr(services.adapter, "run", run_and_cancel)
    d = create_academic_data(tenant.inst)
    run(tenant.as_coord, d["config"])
    gen = ScheduleGeneration.objects.get()
    assert gen.status == GenerationStatus.CANCELLED and gen.solver_status == ""
    assert not Schedule.objects.exists()


def test_invalid_data_fails_generation_with_diagnostics(tenant, run):
    d = create_academic_data(tenant.inst, session_duration=3)  # el motor solo tiene franjas de 1 y 2 h
    run(tenant.as_coord, d["config"])
    gen = ScheduleGeneration.objects.get()
    assert gen.status == GenerationStatus.FAILED
    codes = {e["code"] for e in gen.solver_metadata["validation"]["errors"]}
    assert codes == {"INVALID_SESSION_DURATION"}
    assert not Schedule.objects.exists()


def test_infeasible_is_completed_without_schedule(pro_tenant, run):
    d = create_academic_data(pro_tenant.inst, with_availability=False)
    d["config"].hard_constraints_options = {"disponibilidad_dura": True}
    d["config"].save()
    run(pro_tenant.as_coord, d["config"])
    gen = ScheduleGeneration.objects.get()
    assert gen.status == GenerationStatus.COMPLETED
    assert gen.solver_status == "INFACTIBLE"
    assert not Schedule.objects.exists()
    warnings = {w["code"] for w in gen.solver_metadata["validation_warnings"]}
    assert "TEACHER_WITHOUT_AVAILABILITY" in warnings


def test_unexpected_exception_marks_failed(tenant, run, monkeypatch):
    from apps.scheduling import services

    def boom(problem, **kw):
        raise RuntimeError("explotó")

    monkeypatch.setattr(services.adapter, "run", boom)
    d = create_academic_data(tenant.inst)
    run(tenant.as_coord, d["config"])
    gen = ScheduleGeneration.objects.get()
    assert gen.status == GenerationStatus.FAILED and "explotó" in gen.error_message


def test_generation_requires_license_feature_and_schedule_limit(tenant, run):
    from apps.licensing.models import LicensePlan

    d = create_academic_data(tenant.inst)
    LicensePlan.objects.filter(code="DEMO").update(allow_schedule_generation=False)
    r = run(tenant.as_coord, d["config"])
    assert r.status_code == 403 and r.json()["code"] == "LICENSE_FEATURE_NOT_ALLOWED"
    LicensePlan.objects.filter(code="DEMO").update(allow_schedule_generation=True, max_schedules=1)
    assert run(tenant.as_coord, d["config"]).status_code == 202
    r = run(tenant.as_coord, d["config"])
    assert r.status_code == 403 and r.json()["resource"] == "schedules"


def test_publish_archive_and_export(tenant, pro_tenant, run):
    d = create_academic_data(tenant.inst)
    run(tenant.as_coord, d["config"])
    run(tenant.as_coord, d["config"])
    v1, v2 = Schedule.objects.order_by("version")
    assert tenant.as_viewer.post(f"/api/v1/schedules/{v1.pk}/publish/").status_code == 403
    assert tenant.as_coord.post(f"/api/v1/schedules/{v1.pk}/publish/").data["status"] == "PUBLISHED"
    assert tenant.as_coord.post(f"/api/v1/schedules/{v2.pk}/publish/").data["status"] == "PUBLISHED"
    v1.refresh_from_db()
    assert v1.status == "ARCHIVED"
    assert AuditLog.objects.filter(action="SCHEDULE_PUBLISHED").count() == 2
    # DEMO no permite exportar
    r = tenant.as_viewer.get(f"/api/v1/schedules/{v2.pk}/export/")
    assert r.status_code == 403 and r.json()["code"] == "LICENSE_FEATURE_NOT_ALLOWED"
    # PRO sí
    d2 = create_academic_data(pro_tenant.inst)
    run(pro_tenant.as_coord, d2["config"])
    s = Schedule.objects.get(institution=pro_tenant.inst)
    r = pro_tenant.as_viewer.get(f"/api/v1/schedules/{s.pk}/export/")
    assert r.status_code == 200 and r["Content-Type"].startswith("text/csv")
    assert r.content.decode("utf-8-sig").splitlines()[0].startswith("weekday,start_time")
    r = pro_tenant.as_viewer.get(f"/api/v1/schedules/{s.pk}/export/?fmt=json")
    assert len(r.data["sessions"]) == s.sessions.count()


def test_configuration_validation(tenant):
    d = create_academic_data(tenant.inst)
    base = {"academic_period": str(d["period"].pk), "name": "x"}
    c = tenant.as_coord
    assert c.post("/api/v1/scheduling/configurations/", {**base, "hard_constraints_options": {"foo": 1}},
                  format="json").status_code == 400
    assert c.post("/api/v1/scheduling/configurations/", {**base, "soft_constraints_options": {"R006": 2}},
                  format="json").status_code == 400
    assert c.post("/api/v1/scheduling/configurations/", {**base, "solver_timeout_seconds": 10 ** 6},
                  format="json").status_code == 400
    r = c.post("/api/v1/scheduling/configurations/", base, format="json")
    assert r.status_code == 201
    assert r.data["hard_constraints_options"] == {"turno_duro": False, "disponibilidad_dura": False,
                                                  "conflicto_grupo": False, "modo_duras": "estricto"}


def test_problem_builder_uses_only_active_records(tenant):
    from apps.scheduling.problem_builder import build_problem

    d = create_academic_data(tenant.inst)
    d["assignments"][0].is_active = False
    d["assignments"][0].save()
    d["rooms"][2].is_active = False
    d["rooms"][2].save()
    p = build_problem(tenant.inst, d["period"], d["config"])
    assert len(p.assignments) == 3 and len(p.classrooms) == 2
    assert {t.id for t in p.teachers} == {str(t.pk) for t in d["teachers"]}
    a = next(x for x in p.assignments if x.id == str(d["assignments"][1].pk))
    assert (a.shift, a.educational_program, a.session_duration, a.required_hours) == ("MATUTINO", "ING_SIS", 2, 4)
    assert p.teachers[0].availability[0].start == dt.time(7)
