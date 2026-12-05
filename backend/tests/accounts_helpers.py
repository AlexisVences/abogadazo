"""Create real accounts through the public two-step registration, reading the code from the test outbox."""
import re

from app.services.mailer import get_mailer

PASSWORD = "a secure password"


def outbox_of(http):
    return http.app.dependency_overrides[get_mailer]()


def code_in(message) -> str:
    return re.search(r"\b(\d{6})\b", message.text).group(1)


def start_registration(http, email="ana@example.com", password=PASSWORD, **extra):
    body = {"first_name": "Ana", "last_name": "López", "email": email, "password": password, "accepted_terms": True}
    body.update(extra)
    return http.post("/api/v1/auth/register", json=body)


def confirm(http, registration_id, code):
    return http.post("/api/v1/auth/register/confirm", json={"registration_id": registration_id, "code": code})


def create_account(http, email="ana@example.com", password=PASSWORD, **extra):
    """Register and confirm; returns the confirmation response (201 with a session)."""
    started = start_registration(http, email, password, **extra)
    assert started.status_code == 202, started.text
    return confirm(http, started.json()["registration_id"], code_in(outbox_of(http).messages[-1]))
