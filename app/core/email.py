"""Envío de correo (RF-34, AT-05).

Dos modos, según EMAIL_BACKEND:
- `console` (por defecto): el correo se escribe en el registro del servidor.
  Sirve en local y en las pruebas manuales sin proveedor.
- `smtp`: se envía por SMTP a cualquier proveedor (o a Mailpit en local).
  El envío va en un hilo aparte: no retrasa la respuesta y, si falla, se
  registra el error sin romper la petición.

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
    """Envía por SMTP en un hilo aparte; los fallos solo se registran."""

    def send(self, email: Email) -> None:
        threading.Thread(target=self._deliver, args=(email,), daemon=True).start()

    def _deliver(self, email: Email) -> None:
        message = EmailMessage()
        message["From"] = settings.email_from
        message["To"] = email.to
        message["Subject"] = email.subject
        message.set_content(email.text)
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
                password = settings.smtp_password.get_secret_value() if settings.smtp_password else ""
                if settings.smtp_username and password:
                    server.login(settings.smtp_username, password)
                server.send_message(message)
        except (OSError, smtplib.SMTPException):
            # Sin datos personales en el registro: solo el asunto y el error.
            logger.exception("No se pudo enviar el correo «%s».", email.subject)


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
