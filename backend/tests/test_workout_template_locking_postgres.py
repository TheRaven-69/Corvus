from collections.abc import Coroutine
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from app.db.models import Exercise, User, WorkoutTemplate, WorkoutTemplateExercise
from app.schemas.workout_template import (
    WorkoutTemplateCreate,
    WorkoutTemplateExerciseCreate,
    WorkoutTemplateSetCreate,
    WorkoutTemplateUpdate,
)
from app.services import workout_template as service
from app.services.exceptions import UnavailableExercisesError
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.postgres_locking import commit_while_blocked

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def catalog(
    postgres_sessions: async_sessionmaker[AsyncSession],
) -> tuple[UUID, UUID, UUID]:
    suffix = uuid4().hex[:12]
    owner = User(
        email=f"locking-{suffix}@example.com",
        username=f"locking_{suffix}",
        first_name="Template",
        last_name="Owner",
        password_hash="not-a-real-hash",
    )
    active = Exercise(owner=owner, names={"en": "Bench press"})
    retiring = Exercise(owner=owner, names={"en": "Push-up"})
    async with postgres_sessions() as session:
        session.add_all([owner, active, retiring])
        await session.commit()
    return owner.id, active.id, retiring.id


def template_exercises(*exercise_ids: UUID) -> list[WorkoutTemplateExerciseCreate]:
    return [
        WorkoutTemplateExerciseCreate(
            exercise_id=exercise_id,
            position=position,
            sets=[
                WorkoutTemplateSetCreate(position=0, set_type="working", target_reps=8)
            ],
        )
        for position, exercise_id in enumerate(exercise_ids)
    ]


async def commit_while_writer_waits(
    blocker: AsyncSession,
    writer_pid: int,
    operation: Coroutine[Any, Any, WorkoutTemplate],
    unavailable_id: UUID,
) -> None:
    with pytest.raises(UnavailableExercisesError) as error:
        await commit_while_blocked(blocker, writer_pid, operation)
    assert error.value.exercise_ids == {unavailable_id}


@pytest.mark.parametrize("edit_existing", [False, True])
async def test_template_write_waits_for_archive_and_reads_committed_status(
    postgres_sessions: async_sessionmaker[AsyncSession],
    catalog: tuple[UUID, UUID, UUID],
    edit_existing: bool,
) -> None:
    owner_id, active_id, retiring_id = catalog
    async with postgres_sessions() as blocker, postgres_sessions() as writer:
        if edit_existing:
            template = await service.create_workout_template(
                writer,
                user_id=owner_id,
                data=WorkoutTemplateCreate(
                    name="Push day", exercises=template_exercises(active_id)
                ),
            )
        # Keep the active version in the writer's identity map.
        cached_exercise = await writer.get(Exercise, retiring_id)
        assert cached_exercise is not None and cached_exercise.archived_at is None
        writer_pid = await writer.scalar(select(text("pg_backend_pid()")))
        assert isinstance(writer_pid, int)

        await blocker.execute(
            update(Exercise)
            .where(Exercise.id == retiring_id)
            .values(archived_at=datetime.now(UTC))
        )
        exercises = template_exercises(active_id, retiring_id)
        if edit_existing:
            operation = service.update_workout_template(
                writer,
                user_id=owner_id,
                template_id=template.id,
                data=WorkoutTemplateUpdate(exercises=exercises),
            )
        else:
            operation = service.create_workout_template(
                writer,
                user_id=owner_id,
                data=WorkoutTemplateCreate(name="Push day", exercises=exercises),
            )
        await commit_while_writer_waits(blocker, writer_pid, operation, retiring_id)


async def test_patch_recounts_archived_exercises_after_waiting_for_template_lock(
    postgres_sessions: async_sessionmaker[AsyncSession],
    catalog: tuple[UUID, UUID, UUID],
) -> None:
    owner_id, active_id, archived_id = catalog
    exercises = template_exercises(active_id, archived_id)
    async with postgres_sessions() as blocker, postgres_sessions() as writer:
        template = await service.create_workout_template(
            writer,
            user_id=owner_id,
            data=WorkoutTemplateCreate(name="Push day", exercises=exercises),
        )
        template_id = template.id
        await blocker.execute(
            update(Exercise)
            .where(Exercise.id == archived_id)
            .values(archived_at=datetime.now(UTC))
        )
        await blocker.commit()
        writer_pid = await writer.scalar(select(text("pg_backend_pid()")))
        assert isinstance(writer_pid, int)

        await blocker.execute(
            select(WorkoutTemplate.id)
            .where(WorkoutTemplate.id == template_id)
            .with_for_update()
        )
        await blocker.execute(
            delete(WorkoutTemplateExercise).where(
                WorkoutTemplateExercise.template_id == template_id,
                WorkoutTemplateExercise.exercise_id == archived_id,
            )
        )
        operation = service.update_workout_template(
            writer,
            user_id=owner_id,
            template_id=template_id,
            data=WorkoutTemplateUpdate(exercises=exercises),
        )
        await commit_while_writer_waits(blocker, writer_pid, operation, archived_id)

        stored = await service.get_workout_template(
            blocker, user_id=owner_id, template_id=template_id
        )
        assert [item.exercise_id for item in stored.exercises] == [active_id]
