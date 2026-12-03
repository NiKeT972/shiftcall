"""E-mail: every message is stored (Outbox page) and then either caught locally or really sent.

MAIL_MODE=local (default)
    A small SMTP server (aiosmtpd) runs inside the app on 127.0.0.1:LOCAL_SMTP_PORT. Messages go
    through real SMTP to it and are saved as .eml files under backend/var/outbox. Nothing leaves
    the machine.
MAIL_MODE=smtp
    Sent through SMTP_HOST (e.g. Gmail with an App Password). Because every manager address is
    fictional (@aqualine.example), real sending requires MAIL_REDIRECT_TO: all mail goes there,
    with the intended recipient shown in the subject.
"""
from __future__ import annotations

import asyncio
import logging
import mimetypes
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
from typing import Optional

from .. import db
from ..config import settings
from ..timeutil import naive_ist, now_ist

log = logging.getLogger("shiftcall.mail")
_controller = None


def outbox_dir() -> Path:
    d = settings.var_dir / "outbox"
    d.mkdir(parents=True, exist_ok=True)
    return d


def reports_dir() -> Path:
    d = settings.var_dir / "reports"
    d.mkdir(parents=True, exist_ok=True)
    return d


class _Catcher:
    async def handle_DATA(self, server, session, envelope):  # noqa: N802 - aiosmtpd hook name
        name = f"mail_{int(time.time() * 1000)}.eml"
        (outbox_dir() / name).write_bytes(envelope.original_content or envelope.content)
        return "250 Message accepted"


def start_local_smtp() -> None:
    """Start the in-app mail catcher (MAIL_MODE=local)."""
    global _controller
    if settings.mail_mode != "local" or not settings.local_smtp_port or _controller is not None:
        return
    from aiosmtpd.controller import Controller
    try:
        _controller = Controller(_Catcher(), hostname="127.0.0.1", port=settings.local_smtp_port)
        _controller.start()
        log.info("Local mail catcher on 127.0.0.1:%d (Outbox page)", settings.local_smtp_port)
    except Exception as e:  # noqa: BLE001 - port busy etc.: mail is still recorded in the Outbox
        log.warning("Local SMTP catcher not started (%s); emails are still recorded in the Outbox", e)
        _controller = None


def stop_local_smtp() -> None:
    global _controller
    if _controller is not None:
        _controller.stop()
        _controller = None


def _build(to_addr: str, to_name: str, subject: str, html: str, text: str, attachments: list[Path],
           sender: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((settings.smtp_from_name, sender))
    msg["To"] = formataddr((to_name, to_addr))
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    msg.set_content(text or "This email needs an HTML-capable mail client.")
    msg.add_alternative(html, subtype="html")
    for p in attachments:
        ctype, _ = mimetypes.guess_type(p.name)
        main, sub = (ctype or "application/octet-stream").split("/", 1)
        msg.add_attachment(p.read_bytes(), maintype=main, subtype=sub, filename=p.name)
    return msg


def _deliver(msg: EmailMessage) -> str:
    if settings.mail_mode == "local":
        if _controller is None:
            return "captured"  # catcher not running (tests): the Outbox row is the record
        with smtplib.SMTP("127.0.0.1", settings.local_smtp_port, timeout=10) as srv:
            srv.send_message(msg)
        return "captured"
    ctx = ssl.create_default_context()
    pw = settings.smtp_password.replace(" ", "") if "gmail" in settings.smtp_host else settings.smtp_password
    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(settings.smtp_host, 465, context=ctx, timeout=20) as srv:
            srv.login(settings.smtp_user, pw)
            srv.send_message(msg)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as srv:
            srv.starttls(context=ctx)
            srv.login(settings.smtp_user, pw)
            srv.send_message(msg)
    return "sent"


async def send_email(kind: str, to_addr: str, to_name: str, subject: str, html: str, text: str = "",
                     attachments: Optional[list[Path]] = None, period: Optional[str] = None) -> dict:
    """Record the email in the Outbox and deliver it according to MAIL_MODE."""
    attachments = [p for p in (attachments or []) if p.exists()]
    with db.session_scope() as s:
        row = db.Email(kind=kind, to_addr=to_addr, to_name=to_name, subject=subject, html=html,
                       attachments=[p.name for p in attachments], status="pending",
                       created_at=naive_ist(now_ist()), period=period)
        s.add(row)
        s.flush()
        email_id = row.id

    real_to, real_subject = to_addr, subject
    status, detail = "captured", "Caught by the local mail catcher (not delivered)."
    if settings.mail_mode == "smtp":
        if not settings.smtp_configured:
            status, detail = "failed", "MAIL_MODE=smtp but SMTP_USER / SMTP_PASSWORD are not set."
        elif not settings.mail_redirect_to and to_addr.endswith(".example"):
            status, detail = "failed", ("Recipient is fictional; set MAIL_REDIRECT_TO to your own address "
                                        "to receive real copies.")
        else:
            if settings.mail_redirect_to:
                real_to, real_subject = settings.mail_redirect_to, f"[for {to_name}] {subject}"
            detail = f"Sent to {real_to}"
    if status != "failed":
        sender = settings.smtp_from or settings.smtp_user or "shiftcall@aqualine.example"
        msg = _build(real_to, to_name, real_subject, html, text, attachments, sender)
        try:
            status = await asyncio.to_thread(_deliver, msg)
        except smtplib.SMTPAuthenticationError:
            status, detail = "failed", "SMTP login rejected. For Gmail use a 16-letter App Password."
        except Exception as e:  # noqa: BLE001
            status, detail = "failed", f"{type(e).__name__}: {e}"
    with db.session_scope() as s:
        row = s.get(db.Email, email_id)
        row.status, row.detail = status, detail
    if status == "failed":
        log.warning("email %s to %s failed: %s", email_id, to_addr, detail)
    return {"id": email_id, "status": status, "detail": detail}
