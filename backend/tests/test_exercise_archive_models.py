from datetime import UTC, datetime

import pytest
from app.db.models import Exercise, User
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_exercise_is_active_by_default(db_session: AsyncSession) -> None:
    exercise = Exercise(code="bench_press", names={"en": "Bench press"})
    db_session.add(exercise)
    await db_session.commit()
    db_session.expire_all()

    saved = (await db_session.scalars(select(Exercise))).one()

    assert saved.archived_at is None


@pytest.mark.asyncio
async def test_exercise_preserves_archive_time_identity_and_owner(
    db_session: AsyncSession,
) -> None:
    archived_at = datetime(2026, 10, 14, 12, 0, tzinfo=UTC)
    owner = User(
        email="archive-test@example.com",
        username="archive_test",
        first_name="Archive",
        last_name="Test",
        password_hash="not-a-real-password-hash",
    )
    exercise = Exercise(
        owner=owner,
        names={"en": "My press"},
        archived_at=archived_at,
    )
    db_session.add(exercise)
    await db_session.commit()
    exercise_id = exercise.id
    owner_id = owner.id
    db_session.expire_all()

    saved = (
        await db_session.scalars(select(Exercise).where(Exercise.id == exercise_id))
    ).one()

    assert saved.owner_user_id == owner_id
    assert saved.names == {"en": "My press"}
    assert saved.code is None
    assert saved.archived_at is not None
    # SQLite drops timezone metadata; this assertion checks the stored instant.
    assert saved.archived_at.replace(tzinfo=UTC) == archived_at
