from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Exercise, ExerciseMuscleGroup, MuscleGroup


async def list_muscle_groups(
    session: AsyncSession,
) -> list[MuscleGroup]:
    statement = (
        select(MuscleGroup)
        .options(selectinload(MuscleGroup.parent))
        .order_by(MuscleGroup.sort_order, MuscleGroup.code)
    )
    result = await session.execute(statement)

    return list(result.scalars())


async def get_muscle_groups_by_codes(
    session: AsyncSession,
    codes: list[str],
) -> list[MuscleGroup]:
    if not codes:
        return []

    statement = (
        select(MuscleGroup)
        .where(MuscleGroup.code.in_(codes))
        .options(selectinload(MuscleGroup.parent))
        .order_by(MuscleGroup.sort_order, MuscleGroup.code)
    )
    result = await session.execute(statement)

    return list(result.scalars())


async def create_custom_exercise(
    session: AsyncSession,
    *,
    owner_user_id: UUID,
    names: dict[str, str],
    muscle_targets: list[ExerciseMuscleGroup],
) -> Exercise:
    exercise = Exercise(
        owner_user_id=owner_user_id,
        code=None,
        names=names,
        muscle_targets=muscle_targets,
    )

    session.add(exercise)
    await session.flush()

    return exercise


async def list_visible_exercises(
    session: AsyncSession,
    user_id: UUID,
) -> list[Exercise]:
    statement = (
        select(Exercise)
        .where(
            Exercise.archived_at.is_(None),
            or_(
                Exercise.owner_user_id.is_(None),
                Exercise.owner_user_id == user_id,
            ),
        )
        .options(
            selectinload(Exercise.muscle_targets)
            .selectinload(ExerciseMuscleGroup.muscle_group)
            .selectinload(MuscleGroup.parent),
        )
        .order_by(Exercise.created_at, Exercise.id)
    )
    result = await session.execute(statement)

    return list(result.scalars())


def _visible_exercises_by_ids_statement(
    user_id: UUID,
    exercise_ids: set[UUID],
) -> Select[tuple[Exercise]]:
    return (
        select(Exercise)
        .where(
            Exercise.id.in_(exercise_ids),
            or_(
                Exercise.owner_user_id.is_(None),
                Exercise.owner_user_id == user_id,
            ),
        )
        .options(
            selectinload(Exercise.muscle_targets)
            .selectinload(ExerciseMuscleGroup.muscle_group)
            .selectinload(MuscleGroup.parent),
        )
        .order_by(Exercise.id)
    )


async def get_visible_exercises_by_ids(
    session: AsyncSession,
    *,
    user_id: UUID,
    exercise_ids: set[UUID],
    lock_for_share: bool = False,
) -> list[Exercise]:
    if not exercise_ids:
        return []

    statement = _visible_exercises_by_ids_statement(user_id, exercise_ids)
    if lock_for_share:
        statement = statement.with_for_update(of=Exercise, read=True).execution_options(
            populate_existing=True
        )

    return list(await session.scalars(statement))


async def get_selectable_exercises_by_ids(
    session: AsyncSession,
    *,
    user_id: UUID,
    exercise_ids: set[UUID],
    lock_for_share: bool = False,
) -> list[Exercise]:
    if not exercise_ids:
        return []

    statement = _visible_exercises_by_ids_statement(user_id, exercise_ids).where(
        Exercise.archived_at.is_(None)
    )
    if lock_for_share:
        statement = statement.with_for_update(of=Exercise, read=True).execution_options(
            populate_existing=True
        )

    return list(await session.scalars(statement))


async def get_visible_exercise_by_id(
    session: AsyncSession,
    *,
    user_id: UUID,
    exercise_id: UUID,
    for_update: bool = False,
) -> Exercise | None:
    statement = _visible_exercises_by_ids_statement(user_id, {exercise_id})

    if for_update:
        statement = statement.with_for_update(of=Exercise).execution_options(
            populate_existing=True
        )

    result = await session.execute(statement)

    return result.scalar_one_or_none()


async def replace_exercise_muscle_targets(
    session: AsyncSession,
    *,
    exercise: Exercise,
    muscle_targets: list[tuple[MuscleGroup, str]],
) -> None:
    existing_by_code = {
        target.muscle_group_code: target for target in exercise.muscle_targets
    }
    replacement: list[ExerciseMuscleGroup] = []

    for group, role in muscle_targets:
        target = existing_by_code.get(group.code)
        if target is None:
            target = ExerciseMuscleGroup(muscle_group=group, role=role)
        else:
            target.role = role

        replacement.append(target)

    exercise.muscle_targets = replacement
    exercise.updated_at = datetime.now(UTC)
    await session.flush()


async def archive_exercise(
    session: AsyncSession,
    *,
    exercise: Exercise,
    archived_at: datetime,
) -> None:
    exercise.archived_at = archived_at
    exercise.updated_at = archived_at
    await session.flush()
