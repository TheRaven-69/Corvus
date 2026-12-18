from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Exercise, ExerciseMuscleGroup, MuscleGroup
from app.repositories import exercise as exercise_repository
from app.schemas.exercise import (
    ExerciseCopy,
    ExerciseCreate,
    ExerciseUpdate,
    MuscleTargetInput,
)
from app.services.exceptions.exercise import (
    ArchivedExerciseError,
    ConflictingMuscleGroupsError,
    ExerciseCopyNotAllowedError,
    ExerciseNotFoundError,
    SystemExerciseModificationError,
    UnknownMuscleGroupsError,
)


async def list_muscle_groups(
    session: AsyncSession,
) -> list[MuscleGroup]:
    return await exercise_repository.list_muscle_groups(session)


async def list_visible_exercises(
    session: AsyncSession,
    user_id: UUID,
) -> list[Exercise]:
    return await exercise_repository.list_visible_exercises(
        session,
        user_id,
    )


async def _resolve_muscle_targets(
    session: AsyncSession,
    targets: list[MuscleTargetInput],
) -> list[tuple[MuscleGroup, str]]:
    codes = [target.code for target in targets]
    groups = await exercise_repository.get_muscle_groups_by_codes(session, codes)
    groups_by_code = {group.code: group for group in groups}

    unknown_codes = [code for code in codes if code not in groups_by_code]
    if unknown_codes:
        raise UnknownMuscleGroupsError(unknown_codes)

    resolved = [(groups_by_code[target.code], target.role) for target in targets]
    for group, _ in resolved:
        parent_code = group.parent_code
        if parent_code is not None and parent_code in groups_by_code:
            raise ConflictingMuscleGroupsError(parent_code, group.code)

    return resolved


async def create_custom_exercise(
    session: AsyncSession,
    *,
    user_id: UUID,
    data: ExerciseCreate,
) -> Exercise:
    try:
        resolved = await _resolve_muscle_targets(session, data.muscle_targets)
        exercise = await exercise_repository.create_custom_exercise(
            session,
            owner_user_id=user_id,
            names={data.locale: data.name},
            muscle_targets=[
                ExerciseMuscleGroup(muscle_group=group, role=role)
                for group, role in resolved
            ],
        )
        await session.commit()
        return exercise
    except Exception:
        await session.rollback()
        raise


async def _get_owned_exercise_for_update(
    session: AsyncSession,
    *,
    user_id: UUID,
    exercise_id: UUID,
) -> Exercise:
    exercise = await exercise_repository.get_visible_exercise_by_id(
        session,
        user_id=user_id,
        exercise_id=exercise_id,
        for_update=True,
    )
    if exercise is None:
        raise ExerciseNotFoundError("Exercise not found")
    if exercise.owner_user_id is None:
        raise SystemExerciseModificationError("System exercises cannot be modified")

    return exercise


async def update_custom_exercise(
    session: AsyncSession,
    *,
    user_id: UUID,
    exercise_id: UUID,
    data: ExerciseUpdate,
) -> Exercise:
    try:
        exercise = await _get_owned_exercise_for_update(
            session, user_id=user_id, exercise_id=exercise_id
        )
        if exercise.archived_at is not None:
            raise ArchivedExerciseError("Archived exercises cannot be edited")

        resolved = None
        if data.muscle_targets is not None:
            resolved = await _resolve_muscle_targets(session, data.muscle_targets)

        if data.name is not None and data.locale is not None:
            exercise.names = {**exercise.names, data.locale: data.name}

        if resolved is not None:
            await exercise_repository.replace_exercise_muscle_targets(
                session, exercise=exercise, muscle_targets=resolved
            )
        else:
            exercise.updated_at = datetime.now(UTC)

        await session.commit()
        return exercise
    except Exception:
        await session.rollback()
        raise


async def archive_custom_exercise(
    session: AsyncSession,
    *,
    user_id: UUID,
    exercise_id: UUID,
) -> None:
    try:
        exercise = await _get_owned_exercise_for_update(
            session, user_id=user_id, exercise_id=exercise_id
        )
        if exercise.archived_at is None:
            await exercise_repository.archive_exercise(
                session, exercise=exercise, archived_at=datetime.now(UTC)
            )

        await session.commit()
    except Exception:
        await session.rollback()
        raise


async def copy_system_exercise(
    session: AsyncSession,
    *,
    user_id: UUID,
    exercise_id: UUID,
    data: ExerciseCopy,
) -> Exercise:
    try:
        source = await exercise_repository.get_visible_exercise_by_id(
            session, user_id=user_id, exercise_id=exercise_id
        )
        if source is None:
            raise ExerciseNotFoundError("Exercise not found")
        if source.owner_user_id is not None:
            raise ExerciseCopyNotAllowedError("Only system exercises can be copied")

        names = dict(source.names)
        if data.name is not None and data.locale is not None:
            names[data.locale] = data.name

        if data.muscle_targets is None:
            resolved = [
                (target.muscle_group, target.role) for target in source.muscle_targets
            ]
        else:
            resolved = await _resolve_muscle_targets(session, data.muscle_targets)

        copied = await exercise_repository.create_custom_exercise(
            session,
            owner_user_id=user_id,
            names=names,
            muscle_targets=[
                ExerciseMuscleGroup(muscle_group=group, role=role)
                for group, role in resolved
            ],
        )
        await session.commit()
        return copied
    except Exception:
        await session.rollback()
        raise
