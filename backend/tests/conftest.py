import datetime as dt
import io

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.common.roles import Role
from apps.institutions.models import Institution, InstitutionMembership
from apps.licensing.models import LicensePlan
from apps.licensing.services import assign_demo_license

PASSWORD = "S3gura-Contrasena!"
DEMO_TEACHERS = 3  # valor del plan DEMO en las pruebas (configurable vía seed_license_plans)


@pytest.fixture(autouse=True)
def plans(db):
    call_command("seed_license_plans", demo_max_teachers=DEMO_TEACHERS, demo_max_users=3, demo_max_periods=2,
                 demo_max_schedules=5, demo_days=30, stdout=io.StringIO())
    return {p.code: p for p in LicensePlan.objects.all()}


def make_user(email, **extra):
    return User.objects.create_user(email=email, password=PASSWORD, first_name="N", last_name="A", **extra)


def make_institution(code, admin=None, plan=None):
    inst = Institution.objects.create(name=code.upper(), code=code)
    lic = assign_demo_license(inst)
    if plan is not None:
        lic.plan = plan
        lic.save()
    if admin is not None:
        InstitutionMembership.objects.create(institution=inst, user=admin, role=Role.INSTITUTION_ADMIN)
    return inst


def client_for(user, institution=None):
    c = APIClient()
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
    if institution is not None:
        c.defaults["HTTP_X_INSTITUTION_ID"] = str(institution.pk)
    return c


class Tenant:
    """Institución con un usuario por rol y clientes autenticados."""

    def __init__(self, code, plan=None):
        self.admin = make_user(f"admin@{code}.mx")
        self.inst = make_institution(code, admin=self.admin, plan=plan)
        self.coordinator = make_user(f"coord@{code}.mx")
        self.viewer = make_user(f"viewer@{code}.mx")
        InstitutionMembership.objects.create(institution=self.inst, user=self.coordinator, role=Role.COORDINATOR)
        InstitutionMembership.objects.create(institution=self.inst, user=self.viewer, role=Role.VIEWER)
        self.as_admin = client_for(self.admin, self.inst)
        self.as_coord = client_for(self.coordinator, self.inst)
        self.as_viewer = client_for(self.viewer, self.inst)


@pytest.fixture
def tenant(db):
    return Tenant("uni-a")


@pytest.fixture
def other_tenant(db):
    return Tenant("uni-b")


@pytest.fixture
def pro_tenant(db, plans):
    return Tenant("uni-pro", plan=plans["PRO"])


# ---------------------------------------------------------------- datos académicos


def create_academic_data(inst, *, teachers=2, with_availability=True, session_duration=2, hours=4):
    """Escenario pequeño y factible: 2 grupos, 2 materias, 2 docentes, 3 salones."""
    from apps.academics.models import AcademicGroup, AcademicPeriod, Classroom, Subject, Teacher, TeachingAssignment
    from apps.availability.models import TeacherAvailability
    from apps.scheduling.models import SchedulingConfiguration

    period = AcademicPeriod.objects.create(institution=inst, name="2026-A", code="2026A",
                                           start_date=dt.date(2026, 1, 10), end_date=dt.date(2026, 6, 30))
    groups = [
        AcademicGroup.objects.create(institution=inst, academic_period=period, name=f"Grupo {i}", code=f"G{i}",
                                     shift="MATUTINO", educational_program="ING_SIS", student_count=30)
        for i in (1, 2)
    ]
    subjects = [
        Subject.objects.create(institution=inst, name=n, code=n[:3].upper(), hours_per_week=hours,
                               session_duration=session_duration)
        for n in ("Matemáticas", "Programación")
    ]
    ts = [
        Teacher.objects.create(institution=inst, employee_number=f"E{i}", first_name=f"Docente{i}", last_name="X")
        for i in range(teachers)
    ]
    rooms = [Classroom.objects.create(institution=inst, name=f"Aula {c}", building="A", code=c, capacity=40)
             for c in ("101", "102", "103")]
    assignments = []
    for gi, g in enumerate(groups):
        for si, s in enumerate(subjects):
            assignments.append(TeachingAssignment.objects.create(
                institution=inst, academic_period=period, teacher=ts[si % len(ts)], subject=s, academic_group=g,
                required_hours=hours))
    if with_availability:
        for t in ts:
            for wd in ("MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY"):
                TeacherAvailability.objects.create(institution=inst, teacher=t, weekday=wd,
                                                   start_time=dt.time(7), end_time=dt.time(14))
    config = SchedulingConfiguration.objects.create(institution=inst, academic_period=period, name="Default",
                                                    solver_timeout_seconds=20, solver_threads=1, random_seed=0)
    return dict(period=period, groups=groups, subjects=subjects, teachers=ts, rooms=rooms,
                assignments=assignments, config=config)
