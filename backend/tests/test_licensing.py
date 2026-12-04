import io
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.db import connection
from django.utils import timezone

from apps.academics.models import Teacher
from apps.licensing.models import InstitutionLicense, LicensePlan, LicenseStatus
from apps.licensing.services import change_plan, expire_licenses
from tests.conftest import DEMO_TEACHERS, create_academic_data

pytestmark = pytest.mark.django_db


def add_teacher(client, n):
    return client.post("/api/v1/teachers/", {"employee_number": f"N{n}", "first_name": "D", "last_name": str(n)},
                       format="json")


def test_demo_teacher_limit_blocks_and_reports_payload(tenant):
    for i in range(DEMO_TEACHERS):
        assert add_teacher(tenant.as_coord, i).status_code == 201
    r = add_teacher(tenant.as_coord, 99)
    assert r.status_code == 403
    assert r.json() == {
        "code": "LICENSE_LIMIT_REACHED",
        "message": "Se alcanzó el límite de docentes permitido por la licencia.",
        "limit": DEMO_TEACHERS,
        "current": DEMO_TEACHERS,
        "resource": "teachers",
    }
    # las consultas siguen funcionando
    assert tenant.as_viewer.get("/api/v1/teachers/").data["count"] == DEMO_TEACHERS


def test_limit_is_configurable_from_plan_and_override(tenant):
    LicensePlan.objects.filter(code="DEMO").update(max_teachers=1)
    assert add_teacher(tenant.as_coord, 1).status_code == 201
    assert add_teacher(tenant.as_coord, 2).status_code == 403
    InstitutionLicense.objects.filter(institution=tenant.inst).update(max_teachers_override=2)
    assert add_teacher(tenant.as_coord, 2).status_code == 201
    assert add_teacher(tenant.as_coord, 3).json()["limit"] == 2


def test_only_active_records_count_and_reactivation_is_checked(tenant):
    ids = [add_teacher(tenant.as_coord, i).data["id"] for i in range(DEMO_TEACHERS)]
    tenant.as_coord.delete(f"/api/v1/teachers/{ids[0]}/")  # baja lógica libera cupo
    assert add_teacher(tenant.as_coord, 50).status_code == 201
    r = tenant.as_coord.patch(f"/api/v1/teachers/{ids[0]}/", {"is_active": True}, format="json")
    assert r.status_code == 403 and r.json()["code"] == "LICENSE_LIMIT_REACHED"
    # crear directamente inactivo no consume cupo
    r = tenant.as_coord.post("/api/v1/teachers/", {"employee_number": "Z", "first_name": "a", "last_name": "b",
                                                    "is_active": False}, format="json")
    assert r.status_code == 201


def test_user_limit(tenant):
    # DEMO de pruebas: 3 usuarios; el tenant ya tiene admin, coordinador y consulta
    r = tenant.as_admin.post("/api/v1/users/", {"email": "nuevo@uni-a.mx", "password": "Clave-Segura-123",
                                                "first_name": "N", "last_name": "U"}, format="json")
    assert r.status_code == 403 and r.json()["resource"] == "users"
    LicensePlan.objects.filter(code="DEMO").update(max_users=4)
    r = tenant.as_admin.post("/api/v1/users/", {"email": "nuevo@uni-a.mx", "password": "Clave-Segura-123",
                                                "first_name": "N", "last_name": "U", "role": "COORDINATOR"},
                             format="json")
    assert r.status_code == 201, r.data
    assert r.data["membership"]["role"] == "COORDINATOR"


def test_period_limit(tenant):
    for i in range(2):
        assert tenant.as_coord.post("/api/v1/periods/", {"name": f"P{i}", "code": f"P{i}", "start_date": "2026-01-01",
                                                         "end_date": "2026-06-01"}, format="json").status_code == 201
    r = tenant.as_coord.post("/api/v1/periods/", {"name": "P9", "code": "P9", "start_date": "2026-01-01",
                                                  "end_date": "2026-06-01"}, format="json")
    assert r.status_code == 403 and r.json()["resource"] == "academic_periods"


def test_expired_license_blocks_protected_writes_but_not_reads(tenant):
    add_teacher(tenant.as_coord, 1)
    InstitutionLicense.objects.filter(institution=tenant.inst).update(expires_at=timezone.now() - timedelta(days=1))
    r = add_teacher(tenant.as_coord, 2)
    assert r.status_code == 403 and r.json()["code"] == "LICENSE_INACTIVE" and r.json()["status"] == "EXPIRED"
    assert tenant.as_viewer.get("/api/v1/teachers/").data["count"] == 1
    status = tenant.as_viewer.get("/api/v1/licensing/status/").json()
    assert status["status"] == "EXPIRED" and status["is_valid"] is False
    assert expire_licenses() == 1
    assert InstitutionLicense.objects.get(institution=tenant.inst).status == LicenseStatus.EXPIRED


@pytest.mark.parametrize("status", [LicenseStatus.SUSPENDED, LicenseStatus.REVOKED])
def test_suspended_or_revoked(tenant, status):
    InstitutionLicense.objects.filter(institution=tenant.inst).update(status=status)
    assert add_teacher(tenant.as_coord, 1).json()["status"] == status


def test_plan_change_keeps_data_and_lifts_limits(tenant, plans):
    for i in range(DEMO_TEACHERS):
        add_teacher(tenant.as_coord, i)
    assert add_teacher(tenant.as_coord, 99).status_code == 403
    lic = InstitutionLicense.objects.get(institution=tenant.inst)
    change_plan(lic, plans["PRO"], by=tenant.admin)
    assert Teacher.objects.filter(institution=tenant.inst).count() == DEMO_TEACHERS
    assert add_teacher(tenant.as_coord, 99).status_code == 201
    # downgrade: no se borra nada, solo se bloquean nuevas altas
    change_plan(lic, plans["DEMO"], by=tenant.admin)
    assert Teacher.objects.filter(institution=tenant.inst, is_active=True).count() == DEMO_TEACHERS + 1
    assert add_teacher(tenant.as_coord, 100).status_code == 403
    from apps.audit.models import AuditLog

    assert AuditLog.objects.filter(action="LICENSE_PLAN_CHANGED").count() == 2


def test_license_endpoints(tenant):
    add_teacher(tenant.as_coord, 1)
    cur = tenant.as_viewer.get("/api/v1/licensing/current/").json()
    assert cur["plan"]["code"] == "DEMO" and cur["license_key"].startswith("HOR-")
    usage = tenant.as_viewer.get("/api/v1/licensing/usage/").json()
    assert usage["teachers"] == {"label": "docentes", "current": 1, "limit": DEMO_TEACHERS,
                                 "remaining": DEMO_TEACHERS - 1, "reached": False}
    assert usage["users"]["reached"] is True
    plans = tenant.as_viewer.get("/api/v1/licensing/plans/").json()
    assert {p["code"] for p in plans} == {"DEMO", "BASIC", "PRO", "ENTERPRISE"}
    st = tenant.as_viewer.get("/api/v1/licensing/status/").json()
    assert st["is_demo"] and st["limits_reached"] == ["users"] and st["features"]["exports"] is False


def test_advanced_constraints_require_plan(tenant, pro_tenant):
    d = create_academic_data(tenant.inst)
    body = {"academic_period": str(d["period"].pk), "name": "dura",
            "hard_constraints_options": {"disponibilidad_dura": True}}
    r = tenant.as_coord.post("/api/v1/scheduling/configurations/", body, format="json")
    assert r.status_code == 403 and r.json()["code"] == "LICENSE_FEATURE_NOT_ALLOWED"
    d2 = create_academic_data(pro_tenant.inst)
    body["academic_period"] = str(d2["period"].pk)
    assert pro_tenant.as_coord.post("/api/v1/scheduling/configurations/", body, format="json").status_code == 201


def test_owner_institution_limit(tenant):
    # DEMO: max_institutions=1 y el admin ya posee una
    r = tenant.as_admin.post("/api/v1/institutions/", {"name": "Otra", "code": "otra"}, format="json")
    assert r.status_code == 403 and r.json()["resource"] == "institutions"


def test_seed_command_is_idempotent_and_assigns_demo(db):
    from apps.institutions.models import Institution

    inst = Institution.objects.create(name="Sin licencia", code="sin-lic")
    LicensePlan.objects.filter(code="DEMO").update(max_teachers=42)
    out = io.StringIO()
    call_command("seed_license_plans", "--assign-demo", stdout=out)
    assert LicensePlan.objects.get(code="DEMO").max_teachers == 42  # no sobrescribe lo editado en Admin
    assert InstitutionLicense.objects.get(institution=inst).plan.code == "DEMO"
    call_command("seed_license_plans", "--update", "--demo-max-teachers", "7", stdout=out)
    assert LicensePlan.objects.get(code="DEMO").max_teachers == 7


@pytest.mark.django_db(transaction=True)
def test_check_limit_requires_transaction(tenant):
    from apps.licensing.services import LicenseValidationService

    with pytest.raises(RuntimeError):
        LicenseValidationService.check_limit(tenant.inst, "teachers")


@pytest.mark.postgres
@pytest.mark.django_db(transaction=True)
def test_concurrent_creations_cannot_exceed_limit():
    """Varias altas simultáneas de la misma institución: nunca se supera el límite."""
    import threading

    from django.db import connections

    from apps.licensing.services import license_guard
    from tests.conftest import Tenant

    if connection.vendor != "postgresql":
        pytest.skip("requiere PostgreSQL (SELECT ... FOR UPDATE)")
    call_command("seed_license_plans", "--update", "--demo-max-teachers", str(DEMO_TEACHERS), stdout=io.StringIO())
    t = Tenant("concurrente")
    barrier = threading.Barrier(10)
    results = []

    def worker(n):
        try:
            barrier.wait()
            with license_guard(t.inst, "teachers"):
                Teacher.objects.create(institution=t.inst, employee_number=f"C{n}", first_name="c", last_name="c")
            results.append("ok")
        except Exception as exc:  # noqa: BLE001
            results.append(type(exc).__name__)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(10)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    assert results.count("ok") == DEMO_TEACHERS
    assert results.count("LicenseLimitReached") == 10 - DEMO_TEACHERS
    assert Teacher.objects.filter(institution=t.inst, is_active=True).count() == DEMO_TEACHERS
