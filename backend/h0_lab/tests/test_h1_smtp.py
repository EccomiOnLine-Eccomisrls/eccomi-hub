"""SMTP transport behavior with injected fake socket; no network or mail sent."""
import pytest

from backend.h0_lab.h1_smtp import SmtpOtpSender


class FakeSMTP:
    def __init__(self, host, port, timeout, context=None):
        self.events = []
        self.msg = None
        self.tls_at_creation = context is not None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def ehlo(self):
        self.events.append("ehlo")

    def starttls(self, context):
        assert context.verify_mode is not None
        self.events.append("starttls")

    def login(self, username, password):
        assert username == "example-user"
        assert password == "synthetic-only"
        self.events.append("login")

    def send_message(self, message):
        self.msg = message
        self.events.append("send")


def test_smtp_587_requires_starttls_and_auth():
    sessions = []
    def factory(*args, **kwargs):
        s = FakeSMTP(*args, **kwargs)
        sessions.append(s)
        return s

    mailer = SmtpOtpSender(
        host="smtp.invalid", port=587,
        username="example-user", password="synthetic-only",
        from_email="sender@h1.invalid", smtp_factory=factory,
    )
    mailer.send_code("ceo@h1.invalid", "123456")
    assert sessions[0].events == ["ehlo", "starttls", "ehlo", "login", "send"]
    assert sessions[0].msg["To"] == "ceo@h1.invalid"
    assert "123456" in sessions[0].msg.get_content()


def test_smtps_465_tls_from_connect():
    sessions = []
    def factory(*args, **kwargs):
        s = FakeSMTP(*args, **kwargs)
        sessions.append(s)
        return s

    mailer = SmtpOtpSender(
        host="smtp.invalid", port=465,
        username="example-user", password="synthetic-only",
        from_email="sender@h1.invalid", smtps_factory=factory,
    )
    mailer.send_code("ceo@h1.invalid", "654321")
    assert sessions[0].tls_at_creation
    assert sessions[0].events == ["login", "send"]


def test_bad_configuration_and_real_recipient_rejected():
    with pytest.raises(ValueError):
        SmtpOtpSender(host="smtp.invalid", port=25, username="u",
                      password="p", from_email="a@b.invalid")
    mailer = SmtpOtpSender(
        host="smtp.invalid", port=587,
        username="example-user", password="synthetic-only",
        from_email="sender@h1.invalid",
    )
    with pytest.raises(ValueError):
        mailer.send_code("real@example.com", "123456")
