"""Assign unattributed migrated evaluations to a verified database owner account."""

import argparse

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth import normalize_account_email
from app.db import application_engine
from app.models import Place, User


def attribute_legacy_evaluations(db: Session, owner_email: str) -> int:
    owner_id = db.scalar(
        select(User.id)
        .where(User.email == normalize_account_email(owner_email), User.role == "admin", User.is_active)
        .with_for_update()
    )
    if owner_id is None:
        raise ValueError("Owner email must match an active admin database account")

    result = db.execute(
        update(Place)
        .where(Place.legacy_unattributed, Place.reviewer_id.is_(None))
        .values(reviewer_id=owner_id, legacy_unattributed=False, updated_at=Place.updated_at)
    )
    return result.rowcount


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("owner_email", help="Verified email of the owner database account")
    arguments = parser.parse_args()
    try:
        with Session(application_engine()) as db, db.begin():
            count = attribute_legacy_evaluations(db, arguments.owner_email)
    except ValueError as exc:
        parser.error(str(exc))
    print(f"Attributed {count} legacy evaluations.")


if __name__ == "__main__":
    main()
