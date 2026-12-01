"""Despliegue en Vercel (2026-11-30): tareas programadas por HTTP e IP del cliente tras un proxy."""

from datetime import datetime, timedelta, timezone

import pytest
from pydantic import SecretStr
from starlette.requests import Request

from app.core.config import settings
from app.models import TaskList
from app.routers.auth import _client_ip

JOBS = ["/api/v1/jobs/purge-trash", "/api/v1/jobs/due-emails"]


@pytest.fixture()
def cron_secret(monkeypatch):
    monkeypatch.setattr(settings, "cron_secret", SecretStr("secreto-de-prueba"))
    return "secreto-de-prueba"


@pytest.mark.parametrize("path", JOBS)
def test_jobs_do_not_exist_without_a_secret(api, path):
    assert api.anonymous().get(path).status_code == 404


@pytest.mark.parametrize("path", JOBS)
@pytest.mark.parametrize("header", [None, "Bearer otro", "secreto-de-prueba"])
def test_jobs_reject_a_wrong_secret(api, cron_secret, path, header):
    headers = {"Authorization": header} if header else {}
    assert api.anonymous().get(path, headers=headers).status_code == 401


def test_jobs_run_with_the_secret(api, cron_secret, model_session):
    ana = api.person("ana")
    old = ana.post("/api/v1/lists", json={"name": "Vieja", "description": None, "list_type": "personal"}).json()
    assert ana.delete(f"/api/v1/lists/{old['id']}").status_code == 204
    model_session.get(TaskList, old["id"]).deleted_at = datetime.now(timezone.utc) - timedelta(days=31)
    model_session.commit()

    auth = {"Authorization": f"Bearer {cron_secret}"}
    purged = api.anonymous().get("/api/v1/jobs/purge-trash", headers=auth)
    assert purged.status_code == 200, purged.text
    assert purged.json()["lists"] == 1
    assert model_session.get(TaskList, old["id"]) is None

    emails = api.anonymous().get("/api/v1/jobs/due-emails", headers=auth)
    assert emails.status_code == 200, emails.text
    assert emails.json() == {"emails": 0}


def _request(headers: dict[str, str]) -> Request:
    raw = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": raw, "client": ("10.0.0.1", 1234)})


def test_client_ip_is_the_connection_by_default():
    assert _client_ip(_request({"X-Forwarded-For": "1.2.3.4"})) == "10.0.0.1"


def test_client_ip_comes_from_the_proxy_header_when_configured(monkeypatch):
    monkeypatch.setattr(settings, "client_ip_header", "x-forwarded-for")
    assert _client_ip(_request({"X-Forwarded-For": "1.2.3.4, 10.9.9.9"})) == "1.2.3.4"
    assert _client_ip(_request({})) == "10.0.0.1"
