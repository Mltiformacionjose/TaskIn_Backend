"""Correo (RF-34, CA-13, CA-24): emisores y correos que envía la API.

Los emisores se prueban sin red (SMTP simulado). Los envíos de la API usan la
bandeja `outbox` de conftest: ningún correo sale de verdad.
"""

import logging
import smtplib

import pytest
from pydantic import SecretStr

from app.core import email as email_module
from app.core.config import settings
from app.core.email import ConsoleMailer, Email, SmtpMailer

MESSAGE = Email(to="ana@example.com", subject="Asunto", text="Cuerpo")


# ---------- Emisores (sin base de datos)


def test_console_mailer_writes_the_email_to_the_log(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="app.core.email"):
        ConsoleMailer().send(MESSAGE)

    assert "Correo para ana@example.com · Asunto" in caplog.text
    assert "Cuerpo" in caplog.text


class FakeSMTP:
    """Sustituto de smtplib.SMTP que apunta lo que se le pide."""

    calls: list = []

    def __init__(self, host, port, timeout=None, **kwargs) -> None:
        FakeSMTP.calls.append(("connect", host, port))

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        FakeSMTP.calls.append(("quit",))

    def starttls(self, context=None) -> None:
        FakeSMTP.calls.append(("starttls",))

    def login(self, user, password) -> None:
        FakeSMTP.calls.append(("login", user, password))

    def send_message(self, message) -> None:
        FakeSMTP.calls.append(("send", message["To"], message["Subject"], message["From"]))


@pytest.fixture
def fake_smtp(monkeypatch: pytest.MonkeyPatch):
    FakeSMTP.calls = []
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "email_from", "TaskIn <no-reply@example.com>")
    return FakeSMTP.calls


def test_smtp_mailer_uses_starttls_and_login(monkeypatch: pytest.MonkeyPatch, fake_smtp) -> None:
    monkeypatch.setattr(settings, "smtp_security", "starttls")
    monkeypatch.setattr(settings, "smtp_username", "usuario")
    monkeypatch.setattr(settings, "smtp_password", SecretStr("secreto"))

    SmtpMailer()._deliver(MESSAGE)

    assert fake_smtp == [
        ("connect", "smtp.example.com", 587),
        ("starttls",),
        ("login", "usuario", "secreto"),
        ("send", "ana@example.com", "Asunto", "TaskIn <no-reply@example.com>"),
        ("quit",),
    ]


def test_smtp_mailer_logs_each_delivery_without_the_address(
    monkeypatch: pytest.MonkeyPatch, fake_smtp, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(settings, "smtp_security", "none")
    monkeypatch.setattr(settings, "email_send_mode", "inline")

    with caplog.at_level(logging.INFO, logger="app.core.email"):
        SmtpMailer()._deliver(MESSAGE)

    assert "Enviando el correo «Asunto» (modo inline)" in caplog.text
    assert "Correo «Asunto» enviado." in caplog.text
    assert "ana@example.com" not in caplog.text


def test_smtp_mailer_without_credentials_does_not_log_in(monkeypatch: pytest.MonkeyPatch, fake_smtp) -> None:
    monkeypatch.setattr(settings, "smtp_security", "none")
    monkeypatch.setattr(settings, "smtp_username", None)
    monkeypatch.setattr(settings, "smtp_password", SecretStr(""))

    SmtpMailer()._deliver(MESSAGE)

    assert [call[0] for call in fake_smtp] == ["connect", "send", "quit"]


def test_a_failed_delivery_is_logged_and_never_raises(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(*args, **kwargs):
        raise ConnectionRefusedError("sin servidor")

    monkeypatch.setattr(smtplib, "SMTP", refuse)
    monkeypatch.setattr(settings, "smtp_security", "none")
    with caplog.at_level(logging.ERROR, logger="app.core.email"):
        SmtpMailer()._deliver(MESSAGE)

    assert "No se pudo enviar el correo «Asunto»." in caplog.text
    assert "ana@example.com" not in caplog.text


def test_the_backend_setting_chooses_the_mailer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "email_backend", "smtp")
    assert isinstance(email_module._default_mailer(), SmtpMailer)
    monkeypatch.setattr(settings, "email_backend", "console")
    assert isinstance(email_module._default_mailer(), ConsoleMailer)


# ---------- Correos de la API (con taskin_test)


@pytest.fixture
def team(api):
    ana, luis = api.person("ana"), api.person("luis")
    list_id = ana.post("/api/v1/lists", json={"name": "Equipo", "list_type": "shared"}).json()["id"]
    invitation = ana.post(f"/api/v1/lists/{list_id}/invitations", json={"identifier": "luis"}).json()
    luis.post(f"/api/v1/invitations/{invitation['id']}/accept")
    return ana, luis, list_id


@pytest.mark.integration
def test_assignment_emails_the_newly_assigned_but_not_the_author(team, outbox) -> None:
    ana, luis, list_id = team
    outbox.clear()
    task = ana.post(
        f"/api/v1/lists/{list_id}/tasks",
        json={"title": "Informe", "due_date": "2026-12-01", "assignee_ids": [ana.user_id, luis.user_id]},
    ).json()

    assert outbox.to("ana@example.com") == []
    (mail,) = outbox.to("luis@example.com")
    assert mail.subject == "Te han asignado «Informe»"
    assert "ana te ha asignado la tarea «Informe» en la lista «Equipo»." in mail.text
    assert "Fecha de vencimiento: 2026-12-01" in mail.text
    assert f"{settings.frontend_origin}/lists/{list_id}/tasks/{task['id']}" in mail.text


@pytest.mark.integration
def test_only_new_assignments_send_an_email(team, outbox) -> None:
    ana, luis, list_id = team
    task = ana.post(f"/api/v1/lists/{list_id}/tasks", json={"title": "Informe", "assignee_ids": [luis.user_id]}).json()
    outbox.clear()

    ana.patch(f"/api/v1/tasks/{task['id']}", json={"assignee_ids": [luis.user_id], "title": "Otro"})
    assert outbox == []
    luis.patch(f"/api/v1/tasks/{task['id']}", json={"assignee_ids": [luis.user_id, ana.user_id]})
    assert [m.to for m in outbox] == ["ana@example.com"]


@pytest.mark.integration
def test_the_switch_stops_assignment_emails(team, outbox) -> None:
    ana, luis, list_id = team
    luis.patch("/api/v1/me/settings", json={"notifications_enabled": False})
    outbox.clear()

    ana.post(f"/api/v1/lists/{list_id}/tasks", json={"title": "Informe", "assignee_ids": [luis.user_id]})
    assert outbox == []


@pytest.mark.integration
def test_password_reset_is_always_emailed_even_with_notifications_off(api, outbox) -> None:
    ana = api.person("ana")
    ana.patch("/api/v1/me/settings", json={"notifications_enabled": False})
    outbox.clear()

    api.anonymous().post("/api/v1/auth/password-reset/request", json={"email": "ANA@example.com"})
    (mail,) = outbox
    assert (mail.to, mail.subject) == ("ana@example.com", "Recupera tu contraseña de TaskIn")
    assert f"{settings.frontend_origin}/reset-password?token=" in mail.text
    assert "caduca en 30 minutos" in mail.text

    outbox.clear()
    api.anonymous().post("/api/v1/auth/password-reset/request", json={"email": "nadie@example.com"})
    assert outbox == []


def test_smtp_flush_waits_for_pending_deliveries(monkeypatch: pytest.MonkeyPatch) -> None:
    delivered = []
    mailer = SmtpMailer()
    monkeypatch.setattr(mailer, "_deliver", lambda email: delivered.append(email.to))
    previous = email_module.set_mailer(mailer)
    try:
        email_module.send_email(MESSAGE)
        email_module.flush_emails()
    finally:
        email_module.set_mailer(previous)
    assert delivered == ["ana@example.com"]


def test_flush_is_harmless_for_mailers_without_background_threads() -> None:
    previous = email_module.set_mailer(ConsoleMailer())
    try:
        email_module.flush_emails()
    finally:
        email_module.set_mailer(previous)


def test_inline_mode_sends_before_returning_without_threads(monkeypatch: pytest.MonkeyPatch, fake_smtp) -> None:
    """EMAIL_SEND_MODE=inline (Vercel): el correo ya ha salido cuando `send` termina."""
    monkeypatch.setattr(settings, "smtp_security", "none")
    monkeypatch.setattr(settings, "smtp_username", None)
    monkeypatch.setattr(settings, "email_send_mode", "inline")
    mailer = SmtpMailer()

    mailer.send(MESSAGE)

    assert ("send", "ana@example.com", "Asunto", "TaskIn <no-reply@example.com>") in fake_smtp
    assert mailer._threads == []


def test_background_mode_is_the_default() -> None:
    assert type(settings).model_fields["email_send_mode"].default == "background"


def test_gmail_app_password_spaces_are_removed(monkeypatch: pytest.MonkeyPatch, fake_smtp) -> None:
    """Google muestra la contraseña de aplicación como «abcd efgh ijkl mnop»."""
    monkeypatch.setattr(settings, "smtp_host", "smtp.gmail.com")
    monkeypatch.setattr(settings, "smtp_security", "starttls")
    monkeypatch.setattr(settings, "smtp_username", "taskin@gmail.com")
    monkeypatch.setattr(settings, "smtp_password", SecretStr(" abcd efgh ijkl mnop "))

    SmtpMailer()._deliver(MESSAGE)

    assert ("login", "taskin@gmail.com", "abcdefghijklmnop") in fake_smtp


def test_password_reset_takes_the_same_time_whether_the_account_exists_or_not(api, monkeypatch) -> None:
    """Con el correo enviado antes de responder, el tiempo delataría qué correos están registrados."""
    import app.routers.auth as auth_router

    api.person("ana")
    clock = {"now": 100.0}
    waits: list[float] = []
    monkeypatch.setattr(auth_router, "RESET_MIN_SECONDS", 2.5)
    monkeypatch.setattr(auth_router.time, "monotonic", lambda: clock["now"])
    monkeypatch.setattr(auth_router.time, "sleep", waits.append)

    for email in ("ana@example.com", "nadie@example.com"):
        response = api.anonymous().post("/api/v1/auth/password-reset/request", json={"email": email})
        assert response.status_code == 204

    assert waits == [2.5, 2.5]
