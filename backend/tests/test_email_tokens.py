import re
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.config import TERMS_VERSION
from app.models.domain import EmailToken, EmailTokenPurpose, User
from app.services.mailer import MailDeliveryError, get_mailer
from tests.accounts_helpers import create_account

PASSWORD = "a secure password"
NEW_PASSWORD = "another secure password"


def register(http, email="ana@example.com"):
    return create_account(http, email, PASSWORD)


def login(http, email="ana@example.com", password=PASSWORD):
    return http.post("/api/v1/auth/login", json={"email": email, "password": password})


def headers_for(http, email="ana@example.com", password=PASSWORD):
    return {"Authorization": f"Bearer {login(http, email, password).json()['access_token']}"}


def token_in(message) -> str:
    return re.search(r"token=([A-Za-z0-9_\-]+)", message.text).group(1)


# ---- terms -----------------------------------------------------------------------------------------------------

def test_the_terms_version_is_pinned(client):
    assert TERMS_VERSION == "2026-10-29-borrador"


# ---- password reset --------------------------------------------------------------------------------------------

def test_forgot_password_answers_identically_for_known_and_unknown_emails(client, outbox):
    http, _ = client
    register(http)
    outbox.messages.clear()
    known = http.post("/api/v1/auth/forgot-password", json={"email": "ana@example.com"})
    unknown = http.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert [m.to for m in outbox.messages] == ["ana@example.com"]
    assert "/restablecer-contrasena?token=" in outbox.messages[0].text


def test_forgot_password_for_google_only_account_explains_instead_of_linking(client, outbox):
    http, factory = client
    with factory() as db:
        db.add(User(first_name="G", last_name="U", email="g@example.com", password_hash=None, google_sub="sub-1"))
        db.commit()
    response = http.post("/api/v1/auth/forgot-password", json={"email": "G@example.com"})
    assert response.status_code == 202
    assert len(outbox.messages) == 1
    assert "Google" in outbox.messages[0].text
    assert "token=" not in outbox.messages[0].text and "token=" not in outbox.messages[0].html
    with factory() as db:
        assert db.scalar(select(EmailToken)) is None


def test_reset_password_happy_path_revokes_sessions(client, outbox):
    http, factory = client
    register(http)
    old = headers_for(http)
    http.post("/api/v1/auth/forgot-password", json={"email": "ana@example.com"})
    raw = token_in(outbox.messages[-1])
    with factory() as db:
        reset_row = db.scalar(select(EmailToken).where(EmailToken.purpose == EmailTokenPurpose.RESET))
        assert timedelta(minutes=59) < reset_row.expires_at - datetime.now(timezone.utc) <= timedelta(hours=1)
        assert raw not in reset_row.token_hash
    assert http.post("/api/v1/auth/reset-password", json={"token": raw, "password": NEW_PASSWORD}).status_code == 200
    assert http.get("/api/v1/users/me", headers=old).status_code == 401
    assert login(http, password=PASSWORD).status_code == 401
    assert login(http, password=NEW_PASSWORD).status_code == 200
    with factory() as db:
        user = db.scalar(select(User))
        assert user.token_version == 1
        assert user.email_verified_at is not None  # the mailbox is proven
    assert http.post("/api/v1/auth/reset-password", json={"token": raw, "password": NEW_PASSWORD}).status_code == 400


def test_reset_password_validates_password_and_keeps_token_usable(client, outbox):
    http, _ = client
    register(http)
    outbox.messages.clear()
    http.post("/api/v1/auth/forgot-password", json={"email": "ana@example.com"})
    raw = token_in(outbox.messages[-1])
    assert http.post("/api/v1/auth/reset-password", json={"token": raw, "password": "short"}).status_code == 422
    assert http.post("/api/v1/auth/reset-password", json={"token": raw, "password": NEW_PASSWORD}).status_code == 200


def test_reset_password_rejects_unknown_expired_and_superseded_tokens(client, outbox):
    http, factory = client
    register(http)
    outbox.messages.clear()
    http.post("/api/v1/auth/forgot-password", json={"email": "ana@example.com"})
    first = token_in(outbox.messages[-1])
    http.post("/api/v1/auth/forgot-password", json={"email": "ana@example.com"})
    second = token_in(outbox.messages[-1])
    body = lambda t: {"token": t, "password": NEW_PASSWORD}  # noqa: E731
    unknown = http.post("/api/v1/auth/reset-password", json=body("z" * 43))
    assert unknown.status_code == 400
    superseded = http.post("/api/v1/auth/reset-password", json=body(first))
    assert superseded.status_code == 400 and superseded.json() == unknown.json()
    with factory() as db:
        for row in db.scalars(select(EmailToken).where(EmailToken.purpose == EmailTokenPurpose.RESET)):
            row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert http.post("/api/v1/auth/reset-password", json=body(second)).status_code == 400


def test_a_verify_token_cannot_reset_a_password(client):
    from app.services.email_tokens import issue_token

    http, factory = client
    register(http)
    with factory() as db:
        raw, _ = issue_token(db, db.scalar(select(User)), EmailTokenPurpose.VERIFY)
    assert http.post("/api/v1/auth/reset-password", json={"token": raw, "password": NEW_PASSWORD}).status_code == 400


# ---- mail failures and rate limits -----------------------------------------------------------------------------

class ExplodingMailer:
    def send(self, to, subject, html, text, idempotency_key):
        raise MailDeliveryError("boom")


class CrashingMailer:
    def send(self, to, subject, html, text, idempotency_key):
        raise RuntimeError("unexpected")


@pytest.mark.parametrize("mailer", [ExplodingMailer(), CrashingMailer()])
def test_a_failing_mailer_does_not_break_forgot_password(client, mailer):
    http, _ = client
    register(http)
    http.app.dependency_overrides[get_mailer] = lambda: mailer
    assert http.post("/api/v1/auth/forgot-password", json={"email": "ana@example.com"}).status_code == 202


def test_failure_log_does_not_leak_address(client, caplog):
    http, _ = client
    register(http, "secret.person@example.com")
    http.app.dependency_overrides[get_mailer] = lambda: ExplodingMailer()
    with caplog.at_level("DEBUG"):
        http.post("/api/v1/auth/forgot-password", json={"email": "secret.person@example.com"})
    assert "secret.person@example.com" not in caplog.text
    assert "mail" in caplog.text.lower()


def test_forgot_password_is_rate_limited_per_target(client):
    http, _ = client
    codes = [http.post("/api/v1/auth/forgot-password", json={"email": "ana@example.com"}).status_code for _ in range(5)]
    assert codes[:3] == [202, 202, 202] and 429 in codes


def test_reset_password_is_rate_limited(client):
    http, _ = client
    codes = [
        http.post("/api/v1/auth/reset-password", json={"token": f"{i:043d}", "password": NEW_PASSWORD}).status_code
        for i in range(12)
    ]
    assert codes[-1] == 429


def test_resend_mailer_is_selected_from_settings():
    from app.core.config import Settings
    from app.services.mailer import ConsoleMailer, ResendMailer, build_mailer

    assert isinstance(build_mailer(Settings(resend_api_key=None)), ConsoleMailer)
    assert isinstance(build_mailer(Settings(resend_api_key="re_x")), ResendMailer)
