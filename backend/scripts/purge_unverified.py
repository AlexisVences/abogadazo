"""One-off cleanup: delete accounts created before sign-up required an e-mailed code.

Targets password accounts that never verified their address; administrators and Google accounts are kept.
Run from backend/:  uv run python -m scripts.purge_unverified        (lists, then asks before deleting)
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.domain import User, UserRole


def unverified_accounts(db: Session) -> list[User]:
    return list(db.scalars(
        select(User)
        .where(User.email_verified_at.is_(None), User.google_sub.is_(None), User.role != UserRole.ADMIN)
        .order_by(User.id)
    ))


def delete_accounts(db: Session, users: list[User]) -> int:
    for user in users:
        db.delete(user)  # conversations and tokens go with them (ON DELETE CASCADE)
    db.commit()
    return len(users)


def main() -> None:
    with SessionLocal() as db:
        print(f"Base: {db.get_bind().url.host}/{db.get_bind().url.database}")
        users = unverified_accounts(db)
        if not users:
            print("No hay cuentas sin verificar.")
            return
        for user in users:
            print(f"  #{user.id}  {user.email}  creada {user.created_at:%Y-%m-%d}")
        if input(f'Escribe "borrar" para eliminar estas {len(users)} cuentas: ').strip() != "borrar":
            print("Cancelado. No se borró nada.")
            return
        print(f"Cuentas eliminadas: {delete_accounts(db, users)}")


if __name__ == "__main__":
    main()
