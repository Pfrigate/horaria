import pytest

from apps.academics.models import Teacher, TeachingAssignment
from tests.conftest import create_academic_data

pytestmark = pytest.mark.django_db


def _ids(r):
    return {x["id"] for x in r.data["results"]}


@pytest.mark.parametrize(
    "url,payload,patch",
    [
        ("/api/v1/periods/", {"name": "2026-B", "code": "26B", "start_date": "2026-08-01", "end_date": "2026-12-15"},
         {"name": "Otoño"}),
        ("/api/v1/subjects/", {"name": "Física", "code": "FIS", "hours_per_week": 4, "session_duration": 2},
         {"hours_per_week": 5}),
        ("/api/v1/teachers/", {"employee_number": "100", "first_name": "Eva", "last_name": "Ruiz",
                               "max_hours_per_week": 20}, {"phone": "5551234"}),
        ("/api/v1/classrooms/", {"name": "Lab", "building": "B", "code": "201", "capacity": 25,
                                 "classroom_type": "LABORATORY"}, {"capacity": 30}),
        ("/api/v1/time-slots/", {"weekday": "MONDAY", "start_time": "07:00", "end_time": "08:00"},
         {"end_time": "09:00"}),
    ],
)
def test_crud(tenant, url, payload, patch):
    c = tenant.as_coord
    r = c.post(url, payload, format="json")
    assert r.status_code == 201, r.data
    obj = r.data["id"]
    assert r.data["institution"] == tenant.inst.pk
    assert obj in _ids(c.get(url))
    r = c.patch(f"{url}{obj}/", patch, format="json")
    assert r.status_code == 200, r.data
    assert c.delete(f"{url}{obj}/").status_code == 204


def test_delete_is_logical_for_teachers(tenant):
    t = tenant.as_coord.post("/api/v1/teachers/", {"employee_number": "1", "first_name": "A", "last_name": "B"},
                             format="json").data
    tenant.as_coord.delete(f"/api/v1/teachers/{t['id']}/")
    assert Teacher.objects.get(pk=t["id"]).is_active is False


def test_validation_errors(tenant):
    c = tenant.as_coord
    assert c.post("/api/v1/periods/", {"name": "x", "code": "x", "start_date": "2026-06-01",
                                       "end_date": "2026-01-01"}, format="json").status_code == 400
    assert c.post("/api/v1/time-slots/", {"weekday": "MONDAY", "start_time": "09:00", "end_time": "08:00"},
                  format="json").status_code == 400
    assert c.post("/api/v1/subjects/", {"name": "x", "code": "x", "hours_per_week": 0}, format="json").status_code == 400


def test_assignments_relations(tenant):
    d = create_academic_data(tenant.inst)
    c = tenant.as_coord
    t0, t1 = d["teachers"]
    s0, s1 = d["subjects"]
    g0, g1 = d["groups"]
    # un docente imparte varias materias; una materia la imparten varios docentes/grupos
    assert TeachingAssignment.objects.filter(teacher=t0).values("subject").distinct().count() == 1
    r = c.post("/api/v1/teaching-assignments/", {"academic_period": str(d["period"].pk), "teacher": str(t0.pk),
                                                  "subject": str(s1.pk), "academic_group": str(g0.pk)}, format="json")
    assert r.status_code == 201, r.data
    assert r.data["required_hours"] == s1.hours_per_week  # por defecto, las horas de la materia
    assert TeachingAssignment.objects.filter(teacher=t0).values("subject").distinct().count() == 2
    assert TeachingAssignment.objects.filter(subject=s1).values("teacher").distinct().count() == 2
    # duplicado
    r = c.post("/api/v1/teaching-assignments/", {"academic_period": str(d["period"].pk), "teacher": str(t0.pk),
                                                  "subject": str(s1.pk), "academic_group": str(g0.pk)}, format="json")
    assert r.status_code == 400
    # filtros
    r = c.get(f"/api/v1/teaching-assignments/?teacher={t0.pk}")
    assert r.data["count"] == 3


def test_assignment_group_must_belong_to_period(tenant):
    from datetime import date

    from apps.academics.models import AcademicPeriod

    d = create_academic_data(tenant.inst)
    other = AcademicPeriod.objects.create(institution=tenant.inst, name="B", code="B", start_date=date(2026, 8, 1),
                                          end_date=date(2026, 12, 1))
    r = tenant.as_coord.post("/api/v1/teaching-assignments/", {
        "academic_period": str(other.pk), "teacher": str(d["teachers"][0].pk), "subject": str(d["subjects"][0].pk),
        "academic_group": str(d["groups"][0].pk)}, format="json")
    assert r.status_code == 400 and "academic_group" in r.data


def test_teacher_availability_crud_and_isolation(tenant, other_tenant):
    d = create_academic_data(tenant.inst, with_availability=False)
    t = d["teachers"][0]
    r = tenant.as_coord.post("/api/v1/teacher-availability/", {"teacher": str(t.pk), "weekday": "MONDAY",
                                                               "start_time": "07:00", "end_time": "12:00"},
                             format="json")
    assert r.status_code == 201, r.data
    r = other_tenant.as_coord.post("/api/v1/teacher-availability/", {"teacher": str(t.pk), "weekday": "MONDAY",
                                                                     "start_time": "07:00", "end_time": "12:00"},
                                   format="json")
    assert r.status_code == 400


def test_period_delete_is_logical_even_with_dependents(tenant):
    d = create_academic_data(tenant.inst)
    # el periodo se borra lógicamente (is_active) aunque tenga grupos
    assert tenant.as_coord.delete(f"/api/v1/periods/{d['period'].pk}/").status_code == 204
