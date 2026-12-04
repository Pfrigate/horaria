import pytest

from apps.academics.models import Teacher
from apps.common.roles import Role
from apps.institutions.models import InstitutionMembership
from tests.conftest import client_for, make_user

pytestmark = pytest.mark.django_db

TEACHER = {"employee_number": "E1", "first_name": "Luis", "last_name": "Pérez"}


def test_roles_matrix_on_academic_resources(tenant):
    assert tenant.as_viewer.get("/api/v1/teachers/").status_code == 200
    assert tenant.as_viewer.post("/api/v1/teachers/", TEACHER, format="json").status_code == 403
    assert tenant.as_coord.post("/api/v1/teachers/", TEACHER, format="json").status_code == 201
    assert tenant.as_admin.get("/api/v1/teachers/").data["count"] == 1


def test_membership_and_user_admin_requires_institution_admin(tenant):
    assert tenant.as_coord.get("/api/v1/memberships/").status_code == 403
    assert tenant.as_viewer.get("/api/v1/users/").status_code == 403
    assert tenant.as_coord.get("/api/v1/audit-logs/").status_code == 403
    assert tenant.as_admin.get("/api/v1/memberships/").data["count"] == 3


def test_cross_institution_access_is_invisible(tenant, other_tenant):
    t = Teacher.objects.create(institution=other_tenant.inst, employee_number="X", first_name="A", last_name="B")
    url = f"/api/v1/teachers/{t.pk}/"
    assert tenant.as_admin.get(url).status_code == 404
    assert tenant.as_admin.patch(url, {"first_name": "Hack"}, format="json").status_code == 404
    assert tenant.as_admin.delete(url).status_code == 404
    t.refresh_from_db()
    assert t.first_name == "A" and t.is_active
    assert tenant.as_admin.get("/api/v1/teachers/").data["count"] == 0


def test_header_for_foreign_institution_is_denied(tenant, other_tenant):
    c = client_for(tenant.admin, other_tenant.inst)
    r = c.get("/api/v1/teachers/")
    assert r.status_code == 403 and r.json()["code"] == "INSTITUTION_ACCESS_DENIED"


def test_cannot_reference_foreign_objects_in_fks(tenant, other_tenant):
    from datetime import date

    from apps.academics.models import AcademicPeriod

    foreign = AcademicPeriod.objects.create(institution=other_tenant.inst, name="P", code="P",
                                            start_date=date(2026, 1, 1), end_date=date(2026, 6, 1))
    r = tenant.as_coord.post("/api/v1/groups/", {"academic_period": str(foreign.pk), "name": "G", "code": "G",
                                                  "shift": "MATUTINO", "educational_program": "X"}, format="json")
    assert r.status_code == 400 and "academic_period" in r.json()


def test_multiple_memberships_require_header(tenant, other_tenant):
    InstitutionMembership.objects.create(institution=other_tenant.inst, user=tenant.admin, role=Role.VIEWER)
    c = client_for(tenant.admin)  # sin cabecera
    r = c.get("/api/v1/teachers/")
    assert r.status_code == 400 and r.json()["code"] == "INSTITUTION_REQUIRED"
    # con cabecera, el rol es el de esa institución
    c2 = client_for(tenant.admin, other_tenant.inst)
    assert c2.get("/api/v1/teachers/").status_code == 200
    assert c2.post("/api/v1/teachers/", TEACHER, format="json").status_code == 403


def test_single_membership_resolves_without_header(tenant):
    assert client_for(tenant.coordinator).post("/api/v1/teachers/", TEACHER, format="json").status_code == 201


def test_inactive_membership_loses_access(tenant):
    InstitutionMembership.objects.filter(user=tenant.coordinator).update(is_active=False)
    assert tenant.as_coord.get("/api/v1/teachers/").status_code == 403


def test_superadmin_has_global_access_with_explicit_header(tenant):
    root = make_user("root@horaria.mx", is_superadmin=True)
    assert client_for(root).get("/api/v1/teachers/").status_code == 400  # debe indicar institución
    c = client_for(root, tenant.inst)
    assert c.post("/api/v1/teachers/", TEACHER, format="json").status_code == 201
    assert client_for(root).get("/api/v1/institutions/").data["count"] >= 1


def test_institutions_list_only_own(tenant, other_tenant):
    codes = {i["code"] for i in tenant.as_viewer.get("/api/v1/institutions/").data["results"]}
    assert codes == {"uni-a"}
    r = tenant.as_admin.get(f"/api/v1/institutions/{other_tenant.inst.pk}/")
    assert r.status_code == 404


def test_only_institution_admin_edits_institution(tenant):
    url = f"/api/v1/institutions/{tenant.inst.pk}/"
    assert tenant.as_coord.patch(url, {"name": "X"}, format="json").status_code == 403
    assert tenant.as_admin.patch(url, {"name": "Nueva"}, format="json").status_code == 200


def test_last_admin_cannot_be_removed(tenant):
    m = InstitutionMembership.objects.get(user=tenant.admin, institution=tenant.inst)
    r = tenant.as_admin.patch(f"/api/v1/memberships/{m.pk}/", {"role": "VIEWER"}, format="json")
    assert r.status_code == 409 and r.json()["code"] == "LAST_INSTITUTION_ADMIN"


def test_users_endpoint_does_not_take_over_existing_accounts(tenant, other_tenant):
    """Dar de alta a un email existente crea la membresía, sin tocar su contraseña."""
    from apps.licensing.models import LicensePlan
    from tests.conftest import PASSWORD

    LicensePlan.objects.filter(code="DEMO").update(max_users=10)
    r = tenant.as_admin.post("/api/v1/users/", {"email": other_tenant.viewer.email, "password": "Otra-Clave-123x",
                                                 "role": "VIEWER"}, format="json")
    assert r.status_code == 201
    other_tenant.viewer.refresh_from_db()
    assert other_tenant.viewer.check_password(PASSWORD)
