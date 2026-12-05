from datetime import datetime, timezone

from sqlalchemy import select

from app.models.domain import Conversation, User, UserRole
from scripts.purge_unverified import delete_accounts, unverified_accounts


def test_only_unverified_password_accounts_that_are_not_admins_are_removed(client):
    _, factory = client
    now = datetime.now(timezone.utc)
    with factory() as db:
        def person(email, **extra):
            user = User(first_name="A", last_name="B", email=email, password_hash="x", **extra)
            db.add(user)
            db.flush()
            return user

        stale = person("stale@example.com")
        person("verified@example.com", email_verified_at=now)
        person("google@example.com", google_sub="g-1")
        person("admin@example.com", role=UserRole.ADMIN)
        db.add(Conversation(user_id=stale.id))
        db.commit()
        assert [u.email for u in unverified_accounts(db)] == ["stale@example.com"]
        assert delete_accounts(db, unverified_accounts(db)) == 1
    with factory() as db:
        assert sorted(db.scalars(select(User.email))) == ["admin@example.com", "google@example.com", "verified@example.com"]
        assert db.scalar(select(Conversation)) is None
