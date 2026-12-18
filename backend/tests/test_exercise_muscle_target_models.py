import pytest
from app.db.models import Exercise, ExerciseMuscleGroup, MuscleGroup
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload


@pytest.fixture
def groups() -> tuple[MuscleGroup, MuscleGroup]:
    return (
        MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0),
        MuscleGroup(code="triceps", names={"en": "Triceps"}, sort_order=4),
    )


@pytest.fixture
def linked_exercise(groups: tuple[MuscleGroup, MuscleGroup]) -> Exercise:
    chest, triceps = groups
    return Exercise(
        code="bench_press",
        names={"en": "Bench press"},
        muscle_targets=[
            ExerciseMuscleGroup(muscle_group=chest, role="primary"),
            ExerciseMuscleGroup(muscle_group=triceps, role="secondary"),
        ],
    )


@pytest.mark.asyncio
async def test_exercise_persists_targets_with_roles(
    db_session: AsyncSession, linked_exercise: Exercise
) -> None:
    db_session.add(linked_exercise)
    await db_session.commit()
    exercise_id = linked_exercise.id
    db_session.expire_all()

    saved = (
        await db_session.scalars(select(Exercise).where(Exercise.id == exercise_id))
    ).one()

    assert {
        target.muscle_group.code: target.role for target in saved.muscle_targets
    } == {"chest": "primary", "triceps": "secondary"}
    assert all(target.exercise_id == exercise_id for target in saved.muscle_targets)
    assert all(
        target.muscle_group_code == target.muscle_group.code
        for target in saved.muscle_targets
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["invalid", None])
async def test_exercise_target_rejects_invalid_role(
    db_session: AsyncSession, groups: tuple[MuscleGroup, MuscleGroup], role: str | None
) -> None:
    exercise = Exercise(
        code="bench_press",
        names={"en": "Bench press"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=groups[0], role=role)],
    )
    db_session.add(exercise)

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_exercise_target_has_no_implicit_role(
    db_session: AsyncSession, groups: tuple[MuscleGroup, MuscleGroup]
) -> None:
    exercise = Exercise(
        code="bench_press",
        names={"en": "Bench press"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=groups[0])],
    )
    db_session.add(exercise)

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_exercise_target_rejects_same_code_with_different_roles(
    db_session: AsyncSession, groups: tuple[MuscleGroup, MuscleGroup]
) -> None:
    exercise = Exercise(
        code="bench_press",
        names={"en": "Bench press"},
        muscle_targets=[
            ExerciseMuscleGroup(muscle_group=groups[0], role="primary"),
            ExerciseMuscleGroup(muscle_group=groups[0], role="secondary"),
        ],
    )
    db_session.add(exercise)

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_exercise_target_requires_existing_muscle_group(
    db_session: AsyncSession,
) -> None:
    exercise = Exercise(
        code="bench_press",
        names={"en": "Bench press"},
        muscle_targets=[
            ExerciseMuscleGroup(muscle_group_code="missing", role="primary")
        ],
    )
    db_session.add(exercise)

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()


@pytest.mark.asyncio
async def test_removing_target_preserves_exercise_and_shared_muscle_group(
    db_session: AsyncSession, linked_exercise: Exercise
) -> None:
    db_session.add(linked_exercise)
    await db_session.commit()
    secondary = next(
        target
        for target in linked_exercise.muscle_targets
        if target.role == "secondary"
    )

    linked_exercise.muscle_targets.remove(secondary)
    await db_session.commit()

    assert await db_session.scalar(select(func.count()).select_from(Exercise)) == 1
    assert await db_session.scalar(select(func.count()).select_from(MuscleGroup)) == 2
    targets = (await db_session.scalars(select(ExerciseMuscleGroup))).all()
    assert [(target.muscle_group_code, target.role) for target in targets] == [
        ("chest", "primary")
    ]


@pytest.mark.asyncio
async def test_deleting_exercise_deletes_targets_and_preserves_muscle_groups(
    db_session: AsyncSession, linked_exercise: Exercise
) -> None:
    db_session.add(linked_exercise)
    await db_session.commit()

    await db_session.delete(linked_exercise)
    await db_session.commit()

    assert await db_session.scalar(select(func.count()).select_from(Exercise)) == 0
    assert (
        await db_session.scalar(select(func.count()).select_from(ExerciseMuscleGroup))
        == 0
    )
    assert await db_session.scalar(select(func.count()).select_from(MuscleGroup)) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("load_targets", [False, True])
async def test_referenced_muscle_group_cannot_be_deleted(
    db_session: AsyncSession, linked_exercise: Exercise, load_targets: bool
) -> None:
    db_session.add(linked_exercise)
    await db_session.commit()
    db_session.expire_all()
    statement = select(MuscleGroup).where(MuscleGroup.code == "chest")
    if load_targets:
        statement = statement.options(selectinload(MuscleGroup.exercise_targets))
    group = (await db_session.scalars(statement)).one()

    await db_session.delete(group)

    with pytest.raises(IntegrityError):
        await db_session.commit()

    await db_session.rollback()
