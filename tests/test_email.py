import smtplib

import pytest

from houndmind.config import Email
from houndmind.messaging import EmailMessenger


class FakeServer:
    steps: list = []

    def __init__(self, server, port, local_hostname, timeout, context=None):
        self.steps.append(("connect", server, port, local_hostname))

    def __enter__(self):
        return self

    def __exit__(self, *error):
        pass

    def starttls(self, context):
        assert context.check_hostname
        self.steps.append(("encrypt",))

    def login(self, user, password):
        self.steps.append(("login", user, password))

    def send_message(self, message):
        self.steps.append(("send", message))


@pytest.mark.parametrize(("port", "steps"), [(587, ["connect", "encrypt", "login", "send"]), (465, ["connect", "login", "send"])])
async def test_sends_encrypted(monkeypatch, port, steps):
    FakeServer.steps = []
    monkeypatch.setattr(smtplib, "SMTP", FakeServer)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeServer)
    monkeypatch.setenv("ROBOT_EMAIL_PASSWORD", "pw")
    messenger = EmailMessenger(Email(server="smtp.example.com", port=port, address="me@example.com"), "K9")
    assert await messenger.send("sam@example.com", "Dinner is at seven.") == "sent"
    assert [step[0] for step in FakeServer.steps] == steps
    message = FakeServer.steps[-1][1]
    assert (message["To"], message["From"]) == ("sam@example.com", "K9 <me@example.com>")
    assert message.get_content().strip() == "Dinner is at seven."


async def test_missing_password_fails(monkeypatch):
    monkeypatch.delenv("ROBOT_EMAIL_PASSWORD", raising=False)
    messenger = EmailMessenger(Email(server="s", address="me@example.com"), "K9")
    with pytest.raises(ValueError, match="ROBOT_EMAIL_PASSWORD"):
        await messenger.send("sam@example.com", "Hi")
