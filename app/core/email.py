"""Envío de correo (RF-34, AT-05).

Dos modos, según EMAIL_BACKEND:
- `console` (por defecto): el correo se escribe en el registro del servidor.
  Sirve en local y en las pruebas manuales sin proveedor.
- `smtp`: se envía por SMTP a cualquier proveedor (o a Mailpit en local).
  Con EMAIL_SEND_MODE=background (por defecto) va en un hilo aparte y no
  retrasa la respuesta; con `inline` se envía antes de responder (Vercel,
  donde la función se congela al responder). Si falla, se registra el error
  sin romper la petición.

Las pruebas sustituyen el emisor con `set_mailer` y nunca envían nada.
"""

import logging
import smtplib
import ssl
import threading
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from app.core.config import settings

logger = logging.getLogger(__name__)

SMTP_TIMEOUT_SECONDS = 15


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    text: str


class Mailer(Protocol):
    def send(self, email: Email) -> None: ...


class ConsoleMailer:
    """Escribe el correo en el registro (modo sin proveedor)."""

    def send(self, email: Email) -> None:
        logger.info("Correo para %s · %s\n%s", email.to, email.subject, email.text)


class SmtpMailer:
    """Envía por SMTP (en un hilo aparte o antes de responder); los fallos solo se registran."""

    def __init__(self) -> None:
        self._threads: list[threading.Thread] = []

    def send(self, email: Email) -> None:
        if settings.email_send_mode == "inline":
            self._deliver(email)
            return
        thread = threading.Thread(target=self._deliver, args=(email,), daemon=True)
        self._threads = [t for t in self._threads if t.is_alive()] + [thread]
        thread.start()

    def flush(self, timeout: float = SMTP_TIMEOUT_SECONDS * 2) -> None:
        """Espera a los envíos en curso (para procesos que terminan, como app.jobs)."""
        for thread in self._threads:
            thread.join(timeout)
        self._threads = [t for t in self._threads if t.is_alive()]

    def _deliver(self, email: Email) -> None:
        message = EmailMessage()
        message["From"] = settings.email_from
        message["To"] = email.to
        message["Subject"] = email.subject
        message.set_content(email.text)
        logger.info("Enviando el correo «%s» (modo %s)…", email.subject, settings.email_send_mode)
        try:
            if settings.smtp_security == "ssl":
                server: smtplib.SMTP = smtplib.SMTP_SSL(
                    settings.smtp_host,
                    settings.smtp_port,
                    timeout=SMTP_TIMEOUT_SECONDS,
                    context=ssl.create_default_context(),
                )
            else:
                server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT_SECONDS)
            with server:
                if settings.smtp_security == "starttls":
                    server.starttls(context=ssl.create_default_context())
                password = settings.smtp_password.get_secret_value().strip() if settings.smtp_password else ""
                if settings.smtp_host.lower().endswith("gmail.com"):
                    # Google muestra la contraseña de aplicación en grupos («abcd efgh ijkl mnop»).
                    password = password.replace(" ", "")
                if settings.smtp_username and password:
                    server.login(settings.smtp_username, password)
                server.send_message(message)
        except (OSError, smtplib.SMTPException):
            # Sin datos personales en el registro: solo el asunto y el error.
            logger.exception("No se pudo enviar el correo «%s».", email.subject)
        else:
            logger.info("Correo «%s» enviado.", email.subject)


def _default_mailer() -> Mailer:
    return SmtpMailer() if settings.email_backend == "smtp" else ConsoleMailer()


_mailer: Mailer = _default_mailer()


def set_mailer(mailer: Mailer) -> Mailer:
    """Cambia el emisor (pruebas) y devuelve el anterior."""
    global _mailer
    previous, _mailer = _mailer, mailer
    return previous


def send_email(email: Email) -> None:
    _mailer.send(email)


def flush_emails() -> None:
    """Espera a que salgan los correos en curso, si el emisor envía en segundo plano."""
    flush = getattr(_mailer, "flush", None)
    if flush is not None:
        flush()
