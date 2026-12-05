"""Envío de correo. Backend `outbox` (desarrollo) o `smtp` (producción)."""

import logging
import smtplib
from email.message import EmailMessage

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import EmailOutbox

log = logging.getLogger(__name__)


def send_email(db: Session, *, to: str, subject: str, body: str) -> EmailOutbox:
    s = get_settings()
    entry = EmailOutbox(to_address=to, subject=subject, body=body, backend=s.email_backend, status="queued")
    if s.email_backend == "smtp":
        try:
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject
            msg.set_content(body)
            with smtplib.SMTP(s.smtp_host or "localhost", s.smtp_port, timeout=15) as smtp:
                if s.smtp_starttls:
                    smtp.starttls()
                if s.smtp_user:
                    smtp.login(s.smtp_user, s.smtp_password or "")
                smtp.send_message(msg)
            entry.status = "sent"
            entry.body = "[contenido omitido: enviado por SMTP]"
        except Exception as exc:  # noqa: BLE001
            log.exception("Fallo SMTP")
            entry.status, entry.error = "failed", type(exc).__name__
    else:
        entry.status = "stored"
    db.add(entry)
    return entry
