import pytest

from apps.audit.models import AuditLog
from apps.common.logging import JsonFormatter, scrub

pytestmark = pytest.mark.django_db


def test_academic_changes_are_audited_with_user_and_institution(tenant):
    r = tenant.as_coord.post("/api/v1/teachers/", {"employee_number": "1", "first_name": "A", "last_name": "B"},
                             format="json")
    tid = r.data["id"]
    log = AuditLog.objects.get(action="CREATE", entity="Teacher", entity_id=tid)
    assert log.user == tenant.coordinator and log.institution == tenant.inst
    assert log.changes["employee_number"] == [None, "1"]
    tenant.as_coord.patch(f"/api/v1/teachers/{tid}/", {"first_name": "Z"}, format="json")
    assert AuditLog.objects.get(action="UPDATE", entity="Teacher").changes == {"first_name": ["A", "Z"]}
    tenant.as_coord.delete(f"/api/v1/teachers/{tid}/")
    assert AuditLog.objects.filter(action="DEACTIVATE", entity="Teacher", entity_id=tid).exists()


def test_hard_delete_is_audited(tenant):
    from tests.conftest import create_academic_data

    d = create_academic_data(tenant.inst)
    av = d["teachers"][0].availability.first()
    tenant.as_coord.delete(f"/api/v1/teacher-availability/{av.pk}/")
    assert AuditLog.objects.filter(action="DELETE", entity="TeacherAvailability", entity_id=str(av.pk)).exists()


def test_passwords_never_reach_audit(tenant):
    tenant.admin.set_password("Nueva-Clave-123")
    tenant.admin.save()
    for log in AuditLog.objects.filter(entity="User"):
        assert "password" not in log.changes


def test_audit_endpoint_is_scoped(tenant, other_tenant):
    other_tenant.as_coord.post("/api/v1/teachers/", {"employee_number": "9", "first_name": "x", "last_name": "y"},
                               format="json")
    entities = {x["institution"] for x in tenant.as_admin.get("/api/v1/audit-logs/").data["results"]}
    assert other_tenant.inst.pk not in entities


def test_log_sanitizing():
    assert scrub({"password": "x", "nested": {"refresh": "y"}, "ok": "Bearer abc.def"}) == {
        "password": "***", "nested": {"refresh": "***"}, "ok": "Bearer ***"}
    import logging

    rec = logging.makeLogRecord({"msg": "hola", "levelname": "INFO", "name": "t", "token": "secreto"})
    assert "secreto" not in JsonFormatter().format(rec)
