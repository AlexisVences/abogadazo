"""Two-step sign-up: an e-mailed six-digit code must be confirmed before the account exists.

Limits that matter are counted in the database, because the in-memory limiter forgets everything when the
service scales to zero.
"""
import hashlib
import hmac
import logging
import math
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import TERMS_VERSION, get_settings
from app.core.security import hash_password
from app.models.domain import PendingRegistration, User
from app.services import mailer as mail

logger = logging.getLogger(__name__)

CODE_LIFETIME = timedelta(minutes=15)
RESEND_COOLDOWN = timedelta(seconds=60)
PENDING_RETENTION = timedelta(hours=24)
MAX_ATTEMPTS = 5
MAX_SENDS_PER_EMAIL_PER_HOUR = 5
MAX_SENDS_PER_DAY = 80  # all addresses together: keeps abuse from burning the mail provider's daily quota


class EmailAlreadyRegistered(Exception):
    pass


class CodeExpired(Exception):
    """Unknown registration or code past its lifetime: the two are indistinguishable on purpose."""


class CodeExhausted(Exception):
    pass


class WrongCode(Exception):
    def __init__(self, attempts_left: int) -> None:
        super().__init__("wrong code")
        self.attempts_left = attempts_left


class TooManyCodes(Exception):
    def __init__(self, retry_after: float) -> None:
        super().__init__("too many codes")
        self.retry_after = max(1, math.ceil(retry_after))


class MailUnavailable(Exception):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash_code(registration_id: str, code: str) -> str:
    key = get_settings().jwt_secret_key.encode()
    return hmac.new(key, f"registration:{registration_id}:{code}".encode(), hashlib.sha256).hexdigest()


def _new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _account_exists(db: Session, email: str) -> bool:
    return db.scalar(select(User.id).where(func.lower(User.email) == email)) is not None


def _check_send_limits(db: Session, email: str, now: datetime) -> None:
    """Call inside the transaction that will record the send; the lock serialises concurrent requests."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('registration-mail'))"))
    sent = func.coalesce(func.sum(PendingRegistration.sends), 0)
    hour_ago = now - timedelta(hours=1)
    if db.scalar(select(sent).where(PendingRegistration.email == email,
                                    PendingRegistration.last_sent_at > hour_ago)) >= MAX_SENDS_PER_EMAIL_PER_HOUR:
        raise TooManyCodes(3600)
    if db.scalar(select(sent).where(PendingRegistration.last_sent_at > now - timedelta(days=1))) >= MAX_SENDS_PER_DAY:
        logger.warning("Daily registration mail cap reached")
        raise TooManyCodes(3600)


def _send_code(sender: mail.Mailer, email: str, first_name: str, code: str, key: str) -> None:
    subject, html, body = mail.registration_code_message(first_name, code, int(CODE_LIFETIME.total_seconds() // 60))
    try:
        sender.send(email, subject, html, body, key)
    except Exception as exc:  # the caller must know: a silent failure would strand the person on the code screen
        logger.error("Registration mail failed (%s)", type(exc).__name__)
        raise MailUnavailable() from exc


def start(db: Session, sender: mail.Mailer, *, first_name: str, last_name: str, email: str, password: str) -> str:
    """Store the pending sign-up and mail its code. Returns the registration id. Nothing is kept if the mail fails."""
    if _account_exists(db, email):
        raise EmailAlreadyRegistered()
    password_hash = hash_password(password)
    now = _now()
    db.execute(delete(PendingRegistration).where(PendingRegistration.last_sent_at < now - PENDING_RETENTION))
    _check_send_limits(db, email, now)
    registration_id = secrets.token_urlsafe(32)
    code = _new_code()
    db.add(PendingRegistration(
        id=registration_id, email=email, first_name=first_name, last_name=last_name, password_hash=password_hash,
        code_hash=_hash_code(registration_id, code), terms_version=TERMS_VERSION, terms_accepted_at=now,
        expires_at=now + CODE_LIFETIME, last_sent_at=now,
    ))
    db.flush()
    try:
        _send_code(sender, email, first_name, code, f"register-{registration_id[:24]}-1")
    except MailUnavailable:
        db.rollback()
        raise
    db.commit()
    return registration_id


def resend(db: Session, sender: mail.Mailer, registration_id: str) -> None:
    now = _now()
    row = db.get(PendingRegistration, registration_id, with_for_update=True)
    if row is None or row.last_sent_at < now - PENDING_RETENTION:
        raise CodeExpired()
    wait = row.last_sent_at + RESEND_COOLDOWN - now
    if wait > timedelta(0):
        raise TooManyCodes(wait.total_seconds())
    _check_send_limits(db, row.email, now)
    code = _new_code()
    row.code_hash = _hash_code(row.id, code)
    row.attempts = 0
    row.sends += 1
    row.expires_at = now + CODE_LIFETIME
    row.last_sent_at = now
    try:
        _send_code(sender, row.email, row.first_name, code, f"register-{row.id[:24]}-{row.sends}")
    except MailUnavailable:
        db.rollback()  # the previously mailed code keeps working
        raise
    db.commit()


def confirm(db: Session, registration_id: str, code: str) -> User:
    """Create the account for a correct code. The row lock makes a double submit create one account."""
    row = db.get(PendingRegistration, registration_id, with_for_update=True)
    if row is None or row.expires_at <= _now():
        raise CodeExpired()
    if row.attempts >= MAX_ATTEMPTS:
        raise CodeExhausted()
    if not hmac.compare_digest(row.code_hash, _hash_code(row.id, code)):
        row.attempts += 1
        left = MAX_ATTEMPTS - row.attempts
        db.commit()
        raise WrongCode(left)
    email = row.email
    user = User(first_name=row.first_name, last_name=row.last_name, email=email, password_hash=row.password_hash,
                email_verified_at=_now(), terms_accepted_at=row.terms_accepted_at, terms_version=row.terms_version)
    taken = _account_exists(db, email)
    db.execute(delete(PendingRegistration).where(PendingRegistration.email == email))
    if taken:
        db.commit()
        raise EmailAlreadyRegistered()
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise EmailAlreadyRegistered() from exc
    db.refresh(user)
    return user
