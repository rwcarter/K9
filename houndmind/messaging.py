"""Sending messages to people. Called only through the gate, after the owner has said yes."""

from __future__ import annotations

import asyncio
import json
import os
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path
from typing import Protocol

from .config import Config, Email

PASSWORD_VARIABLE = "ROBOT_EMAIL_PASSWORD"


class Messenger(Protocol):
    async def send(self, address: str, text: str) -> str:
        """Send, and return a short factual description of what happened. Raise if it failed."""
        ...


class DryRunMessenger:
    """Practice mode. Writes the message to a file instead of sending it."""

    def __init__(self, path: Path) -> None:
        self.path = path

    async def send(self, address: str, text: str) -> str:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        record = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "to": address, "text": text}
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
        return "practice mode, so it was saved on this PC and not really sent"


class EmailMessenger:
    """Sends through your own email account, always over an encrypted connection."""

    def __init__(self, settings: Email, robot_name: str) -> None:
        if not settings.server or not settings.address:
            raise ValueError("Fill in server and address under [email] to send email.")
        self.settings = settings
        self.sender = settings.sender_name or robot_name
        self.subject = settings.subject or f"Message from {robot_name}"

    async def send(self, address: str, text: str) -> str:
        password = os.environ.get(PASSWORD_VARIABLE)
        if not password:
            raise ValueError(f"{PASSWORD_VARIABLE} is not set.")
        message = EmailMessage()
        message["From"] = formataddr((self.sender, self.settings.address))
        message["To"] = address
        message["Subject"] = self.subject
        message["Date"] = formatdate(localtime=True)
        message["Message-ID"] = make_msgid(domain=self.settings.address.rpartition("@")[2])
        message.set_content(text)
        await asyncio.to_thread(self._deliver, message, password)
        return "sent"

    def _deliver(self, message: EmailMessage, password: str) -> None:
        s, secure = self.settings, ssl.create_default_context()
        # A fixed local name, because smtplib otherwise tells the server this PC's name.
        if s.port == 465:
            link: smtplib.SMTP = smtplib.SMTP_SSL(s.server, s.port, local_hostname="localhost", timeout=30, context=secure)
        else:
            link = smtplib.SMTP(s.server, s.port, local_hostname="localhost", timeout=30)
        with link:
            if s.port != 465:
                link.starttls(context=secure)
            link.login(s.username or s.address, password)
            link.send_message(message)


def make_messenger(config: Config) -> Messenger:
    if config.messages.service == "dry-run":
        return DryRunMessenger(config.data_dir / "outbox.jsonl")
    if config.messages.service == "email":
        return EmailMessenger(config.email, config.robot.name)
    raise ValueError(f"Unknown message service {config.messages.service!r}. Available: dry-run, email")
