import pytest
from app.db.models import MuscleGroup
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload


@pytest.mark.asyncio
async def test_muscle_group_persists_root_and_region(db_session: AsyncSession) -> None:
    root = MuscleGroup(code="chest", names={"en": "Chest", "uk": "Груди"}, sort_order=0)
    region = MuscleGroup(
        code="chest_upper",
        names={"en": "Upper chest", "uk": "Верх грудей"},
        parent=root,
        sort_order=1,
    )
    db_session.add(region)
    await db_session.commit()
    db_session.expire_all()

    saved = (
        await db_session.scalars(
            select(MuscleGroup)
            .options(selectinload(MuscleGroup.parent))
            .where(MuscleGroup.code == "chest_upper")
        )
    ).one()

    assert saved.parent_code == "chest"
    assert saved.sort_order == 1
    assert saved.parent is not None
    assert saved.parent.code == "chest"
    assert saved.parent.parent_code is None
    assert saved.parent.sort_order == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("sort_order", [-1, None])
async def test_muscle_group_rejects_invalid_sort_order(
    db_session: AsyncSession, sort_order: int | None
) -> None:
    db_session.add(
        MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=sort_order)
    )

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_muscle_group_requires_sort_order(db_session: AsyncSession) -> None:
    db_session.add(MuscleGroup(code="chest", names={"en": "Chest"}))

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_muscle_group_rejects_self_parent(db_session: AsyncSession) -> None:
    db_session.add(
        MuscleGroup(
            code="chest",
            names={"en": "Chest"},
            parent_code="chest",
            sort_order=0,
        )
    )

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_muscle_group_rejects_missing_parent(db_session: AsyncSession) -> None:
    db_session.add(
        MuscleGroup(
            code="chest_upper",
            names={"en": "Upper chest"},
            parent_code="missing",
            sort_order=0,
        )
    )

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_muscle_group_cannot_delete_parent_of_existing_region(
    db_session: AsyncSession,
) -> None:
    root = MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0)
    region = MuscleGroup(
        code="chest_upper", names={"en": "Upper chest"}, parent=root, sort_order=0
    )
    db_session.add(region)
    await db_session.commit()

    await db_session.delete(root)

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()
    assert set(await db_session.scalars(select(MuscleGroup.code))) == {
        "chest",
        "chest_upper",
    }


@pytest.mark.asyncio
async def test_muscle_group_can_delete_region_without_deleting_parent(
    db_session: AsyncSession,
) -> None:
    root = MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0)
    region = MuscleGroup(
        code="chest_upper", names={"en": "Upper chest"}, parent=root, sort_order=0
    )
    db_session.add(region)
    await db_session.commit()

    await db_session.delete(region)
    await db_session.commit()

    assert list(await db_session.scalars(select(MuscleGroup.code))) == ["chest"]
