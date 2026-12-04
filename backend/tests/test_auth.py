import pytest

from apps.audit.models import AuditLog
from apps.common.roles import Role
from apps.institutions.models import InstitutionMembership
from apps.licensing.models import InstitutionLicense
from tests.conftest import PASSWORD, make_user

pytestmark = pytest.mark.django_db

REGISTER = {
    "email": "Rectora@Escuela.mx",
    "password": PASSWORD,
    "first_name": "Ana",
    "last_name": "López",
    "institution": {"name": "Escuela Uno", "code": "escuela-uno"},
}


def login(client, email, password=PASSWORD):
    return client.post("/api/v1/auth/login/", {"email": email, "password": password}, format="json")


def test_register_creates_admin_institution_and_demo_license(client):
    r = client.post("/api/v1/auth/register/", REGISTER, content_type="application/json")
    assert r.status_code == 201, r.content
    body = r.json()
    assert body["email"] == "rectora@escuela.mx"
    assert body["memberships"][0]["role"] == Role.INSTITUTION_ADMIN
    m = InstitutionMembership.objects.get(user__email="rectora@escuela.mx")
    lic = InstitutionLicense.objects.get(institution=m.institution)
    assert lic.plan.is_demo and lic.expires_at is not None and lic.is_valid


def test_register_rejects_duplicate_email_and_weak_password(client):
    make_user("dup@x.mx")
    r = client.post("/api/v1/auth/register/", {**REGISTER, "email": "dup@x.mx"}, content_type="application/json")
    assert r.status_code == 400
    r = client.post("/api/v1/auth/register/", {**REGISTER, "password": "123"}, content_type="application/json")
    assert r.status_code == 400


def test_login_refresh_logout_cycle():
    from rest_framework.test import APIClient

    make_user("u@x.mx")
    c = APIClient()
    r = login(c, "u@x.mx")
    assert r.status_code == 200
    access, refresh = r.data["access"], r.data["refresh"]
    assert AuditLog.objects.filter(action="LOGIN").exists()

    c.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
    assert c.get("/api/v1/auth/me/").data["email"] == "u@x.mx"

    r = c.post("/api/v1/auth/token/refresh/", {"refresh": refresh}, format="json")
    assert r.status_code == 200 and "access" in r.data and "refresh" in r.data
    # rotación: el refresh antiguo queda revocado
    assert c.post("/api/v1/auth/token/refresh/", {"refresh": refresh}, format="json").status_code == 401

    new_refresh = r.data["refresh"]
    assert c.post("/api/v1/auth/logout/", {"refresh": new_refresh}, format="json").status_code == 205
    assert c.post("/api/v1/auth/token/refresh/", {"refresh": new_refresh}, format="json").status_code == 401


def test_bad_credentials_are_rejected_and_audited():
    from rest_framework.test import APIClient

    make_user("u@x.mx")
    assert login(APIClient(), "u@x.mx", "incorrecta").status_code == 401
    log = AuditLog.objects.get(action="LOGIN_FAILED")
    assert "incorrecta" not in str(log.changes)


def test_change_password_revokes_refresh_tokens():
    from rest_framework.test import APIClient

    make_user("u@x.mx")
    c = APIClient()
    tokens = login(c, "u@x.mx").data
    c.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    r = c.post("/api/v1/auth/change-password/",
               {"current_password": "mala", "new_password": "Otra-Clave-Segura-9"}, format="json")
    assert r.status_code == 400
    r = c.post("/api/v1/auth/change-password/",
               {"current_password": PASSWORD, "new_password": "Otra-Clave-Segura-9"}, format="json")
    assert r.status_code == 204
    assert c.post("/api/v1/auth/token/refresh/", {"refresh": tokens["refresh"]}, format="json").status_code == 401
    assert login(APIClient(), "u@x.mx", "Otra-Clave-Segura-9").status_code == 200


@pytest.mark.parametrize("url", ["/api/v1/auth/me/", "/api/v1/teachers/", "/api/v1/schedules/",
                                 "/api/v1/licensing/current/", "/api/v1/scheduling/generations/"])
def test_protected_endpoints_require_authentication(client, url):
    assert client.get(url).status_code == 401


def test_health_is_public(client):
    assert client.get("/api/v1/health/").json() == {"status": "ok"}
