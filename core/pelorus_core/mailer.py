"""Plain SMTP mail, for the office server's notices to ships.

Settings (environment): ``PELORUS_SMTP_HOST`` (mail is off without it), ``PELORUS_SMTP_PORT`` (587),
``PELORUS_SMTP_USER`` / ``PELORUS_SMTP_PASSWORD`` (optional), ``PELORUS_SMTP_FROM`` (defaults to the user),
``PELORUS_SMTP_TLS`` (``starttls`` by default, ``ssl`` for port 465, ``none`` for a trusted relay).
A notice that cannot be sent is recorded by the caller; it never blocks the work it reports.
"""

from __future__ import annotations

import smtplib
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from email.message import EmailMessage


@dataclass(frozen=True)
class Mailer:
    host: str
    sender: str
    port: int = 587
    user: str | None = None
    password: str | None = None
    tls: str = "starttls"  # "starttls" | "ssl" | "none"
    timeout_s: float = 20.0

    def send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        ctx = ssl.create_default_context()
        if self.tls == "ssl":
            smtp: smtplib.SMTP = smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout_s, context=ctx)
        else:
            smtp = smtplib.SMTP(self.host, self.port, timeout=self.timeout_s)
        with smtp:
            if self.tls == "starttls":
                smtp.starttls(context=ctx)
            if self.user:
                smtp.login(self.user, self.password or "")
            smtp.send_message(msg)


def mailer_from_env(env: Mapping[str, str]) -> Mailer | None:
    host = env.get("PELORUS_SMTP_HOST")
    if not host:
        return None
    user = env.get("PELORUS_SMTP_USER") or None
    sender = env.get("PELORUS_SMTP_FROM") or user
    if not sender:
        raise RuntimeError("PELORUS_SMTP_FROM (or PELORUS_SMTP_USER) is required with PELORUS_SMTP_HOST")
    tls = (env.get("PELORUS_SMTP_TLS") or "starttls").lower()
    if tls not in ("starttls", "ssl", "none"):
        raise RuntimeError("PELORUS_SMTP_TLS must be starttls, ssl or none")
    return Mailer(
        host=host,
        sender=sender,
        port=int(env.get("PELORUS_SMTP_PORT") or (465 if tls == "ssl" else 587)),
        user=user,
        password=env.get("PELORUS_SMTP_PASSWORD") or None,
        tls=tls,
    )
