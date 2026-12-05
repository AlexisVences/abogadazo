"""An account exists only after the e-mailed code is confirmed."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.config import TERMS_VERSION, Settings
from app.core.rate_limit import limiter
from app.models.domain import PendingRegistration, User
from app.services import registration
from app.services.mailer import MailDeliveryError, get_mailer
from tests.accounts_helpers import PASSWORD, code_in, confirm, create_account, start_registration


def users(factory):
    with factory() as db:
        return list(db.scalars(select(User)))


def pendings(factory):
    with factory() as db:
        return list(db.scalars(select(PendingRegistration)))


def wrong(code: str) -> str:
    return f"{(int(code) + 1) % 1_000_000:06d}"


def age_pending(factory, **fields):
    with factory() as db:
        for row in db.scalars(select(PendingRegistration)):
            for name, delta in fields.items():
                setattr(row, name, datetime.now(timezone.utc) - delta)
        db.commit()


class BrokenMailer:
    def send(self, *args):
        raise MailDeliveryError("boom")


def test_registering_creates_no_account_until_the_code_is_confirmed(client, outbox):
    http, factory = client
    response = start_registration(http, "  Ana@Example.com ")
    assert response.status_code == 202
    body = response.json()
    assert body["email"] == "ana@example.com" and len(body["registration_id"]) > 30
    assert body["expires_in_seconds"] == 900 and body["resend_after_seconds"] == 60
    assert users(factory) == []
    assert http.post("/api/v1/auth/login", json={"email": "ana@example.com", "password": PASSWORD}).status_code == 401
    [message] = outbox.messages
    code = code_in(message)
    assert message.to == "ana@example.com" and code not in message.subject
    [row] = pendings(factory)
    assert code not in row.code_hash and PASSWORD not in row.password_hash


def test_the_right_code_creates_a_verified_account_and_signs_in(client):
    http, factory = client
    response = create_account(http)
    assert response.status_code == 201
    token = response.json()["access_token"]
    me = http.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["email"] == "ana@example.com" and me["email_verified"] is True and me["role"] == "user"
    [user] = users(factory)
    assert user.terms_accepted_at is not None and user.terms_version == TERMS_VERSION
    assert pendings(factory) == []
    assert http.post("/api/v1/auth/login", json={"email": "ana@example.com", "password": PASSWORD}).status_code == 200


def test_terms_are_required(client, outbox):
    http, factory = client
    assert start_registration(http, accepted_terms=False).status_code == 422
    assert outbox.messages == [] and pendings(factory) == []


def test_wrong_codes_count_down_and_then_block_even_the_right_one(client, outbox):
    http, factory = client
    rid = start_registration(http).json()["registration_id"]
    code = code_in(outbox.messages[-1])
    for left in (4, 3, 2, 1, 0):
        response = confirm(http, rid, wrong(code))
        assert response.status_code == 400
        assert response.json()["detail"]["attempts_left"] == left
    blocked = confirm(http, rid, code)
    assert blocked.status_code == 400 and blocked.json()["detail"]["code"] == "code_exhausted"
    assert users(factory) == []


def test_an_expired_code_or_unknown_registration_is_rejected(client, outbox):
    http, factory = client
    rid = start_registration(http).json()["registration_id"]
    age_pending(factory, expires_at=timedelta(seconds=1))
    expired = confirm(http, rid, code_in(outbox.messages[-1]))
    assert expired.status_code == 400 and expired.json()["detail"]["code"] == "code_expired"
    unknown = confirm(http, "x" * 43, "123456")
    assert unknown.status_code == 400 and unknown.json()["detail"]["code"] == "code_expired"
    assert users(factory) == []


@pytest.mark.parametrize("code", ["12345", "1234567", "abcdef", ""])
def test_malformed_codes_are_a_validation_error_and_cost_no_attempt(client, code):
    http, factory = client
    rid = start_registration(http).json()["registration_id"]
    assert confirm(http, rid, code).status_code == 422
    assert pendings(factory)[0].attempts == 0


def test_confirming_twice_creates_one_account(client, outbox):
    http, factory = client
    rid = start_registration(http).json()["registration_id"]
    code = code_in(outbox.messages[-1])
    assert confirm(http, rid, code).status_code == 201
    assert confirm(http, rid, code).status_code == 400
    assert len(users(factory)) == 1


def test_someone_else_registering_my_email_cannot_swap_my_password(client, outbox):
    http, factory = client
    mine = start_registration(http, password="my own password").json()["registration_id"]
    my_code = code_in(outbox.messages[-1])
    theirs = start_registration(http, password="attacker password").json()["registration_id"]
    their_code = code_in(outbox.messages[-1])
    if their_code != my_code:  # their code lands in MY inbox and is useless with my registration
        assert confirm(http, mine, their_code).status_code == 400
    assert confirm(http, mine, my_code).status_code == 201
    login = lambda p: http.post("/api/v1/auth/login", json={"email": "ana@example.com", "password": p}).status_code  # noqa: E731
    assert login("my own password") == 200 and login("attacker password") == 401
    assert confirm(http, theirs, their_code).status_code == 400
    assert len(users(factory)) == 1


def test_an_existing_account_cannot_be_registered_again(client, outbox):
    http, _ = client
    create_account(http)
    sent = len(outbox.messages)
    assert start_registration(http, "ANA@example.com").status_code == 409
    assert len(outbox.messages) == sent


def test_account_created_elsewhere_while_pending_wins(client, outbox):
    http, factory = client
    rid = start_registration(http).json()["registration_id"]
    with factory() as db:  # e.g. they used "Continue with Google" meanwhile
        db.add(User(first_name="G", last_name="U", email="ana@example.com", google_sub="sub-1"))
        db.commit()
    assert confirm(http, rid, code_in(outbox.messages[-1])).status_code == 409
    assert len(users(factory)) == 1 and pendings(factory) == []


def test_resend_waits_then_replaces_the_code(client, outbox):
    http, factory = client
    rid = start_registration(http).json()["registration_id"]
    first = code_in(outbox.messages[-1])
    resend = lambda: http.post("/api/v1/auth/register/resend", json={"registration_id": rid})  # noqa: E731
    too_soon = resend()
    assert too_soon.status_code == 429 and 0 < int(too_soon.headers["Retry-After"]) <= 60
    confirm(http, rid, wrong(first))
    age_pending(factory, last_sent_at=timedelta(seconds=61), expires_at=timedelta(seconds=1))
    assert resend().status_code == 202
    second = code_in(outbox.messages[-1])
    assert len(outbox.messages) == 2 and pendings(factory)[0].attempts == 0
    if first != second:
        assert confirm(http, rid, first).status_code == 400
    assert confirm(http, rid, second).status_code == 201


def test_resend_of_an_unknown_registration(client, outbox):
    http, _ = client
    response = http.post("/api/v1/auth/register/resend", json={"registration_id": "y" * 43})
    assert response.status_code == 400 and response.json()["detail"]["code"] == "code_expired"
    assert outbox.messages == []


def test_codes_per_address_are_limited_in_the_database_not_only_in_memory(client, outbox):
    http, _ = client
    for _ in range(registration.MAX_SENDS_PER_EMAIL_PER_HOUR):
        assert start_registration(http).status_code == 202
        limiter.reset()  # a Cloud Run restart forgets the in-memory counters
    blocked = start_registration(http)
    assert blocked.status_code == 429 and "Retry-After" in blocked.headers
    assert len(outbox.messages) == registration.MAX_SENDS_PER_EMAIL_PER_HOUR
    assert start_registration(http, "otra@example.com").status_code == 202


def test_a_global_daily_cap_protects_the_mail_quota(client, monkeypatch):
    http, _ = client
    monkeypatch.setattr(registration, "MAX_SENDS_PER_DAY", 2)
    assert start_registration(http, "a@example.com").status_code == 202
    assert start_registration(http, "b@example.com").status_code == 202
    assert start_registration(http, "c@example.com").status_code == 429


def test_if_the_mail_cannot_be_sent_nothing_is_kept_and_the_user_is_told(client, caplog):
    http, factory = client
    http.app.dependency_overrides[get_mailer] = lambda: BrokenMailer()
    with caplog.at_level("DEBUG"):
        response = start_registration(http, "secret.person@example.com")
    assert response.status_code == 503
    assert pendings(factory) == [] and users(factory) == []
    assert "secret.person@example.com" not in caplog.text


def test_a_failed_resend_keeps_the_previous_code_working(client, outbox):
    http, factory = client
    rid = start_registration(http).json()["registration_id"]
    code = code_in(outbox.messages[-1])
    age_pending(factory, last_sent_at=timedelta(seconds=61))
    http.app.dependency_overrides[get_mailer] = lambda: BrokenMailer()
    assert http.post("/api/v1/auth/register/resend", json={"registration_id": rid}).status_code == 503
    assert confirm(http, rid, code).status_code == 201


def test_stale_pending_registrations_are_deleted(client):
    http, factory = client
    start_registration(http, "old@example.com")
    age_pending(factory, last_sent_at=timedelta(hours=25), expires_at=timedelta(hours=24))
    start_registration(http, "new@example.com")
    assert [p.email for p in pendings(factory)] == ["new@example.com"]


def test_confirm_is_rate_limited_per_address_of_origin(client):
    http, _ = client
    codes = [confirm(http, "z" * 43, "000000").status_code for _ in range(32)]
    assert codes[-1] == 429


def test_the_old_link_verification_endpoints_are_gone(client):
    http, _ = client
    assert http.post("/api/v1/auth/verify-email", json={"token": "x" * 43}).status_code == 404
    assert http.post("/api/v1/auth/resend-verification").status_code == 404


def test_production_without_a_mail_key_refuses_instead_of_logging_mails(caplog):
    from app.services.mailer import build_mailer

    mailer = build_mailer(Settings(environment="production", resend_api_key=None, _env_file=None))
    with caplog.at_level("DEBUG"), pytest.raises(MailDeliveryError):
        mailer.send("a@example.com", "s", "<p>token=abc</p>", "token=abc", "k")
    assert "token=abc" not in caplog.text
