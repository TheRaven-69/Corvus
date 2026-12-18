from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from app.db.models import (
    Exercise,
    ExerciseMuscleGroup,
    MuscleGroup,
    User,
    WorkoutTemplate,
    WorkoutTemplateExercise,
    WorkoutTemplateSet,
)
from app.repositories.workout_template import get_workout_template_by_id
from app.schemas.workout_session import (
    WorkoutSessionCreate,
    WorkoutSessionExerciseCreate,
    WorkoutSessionRead,
    WorkoutSessionSetCreate,
)
from app.services import workout_session as service
from app.services.exceptions import UnavailableExercisesError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tests.postgres_locking import commit_while_blocked

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def plan(
    postgres_sessions: async_sessionmaker[AsyncSession],
) -> tuple[UUID, UUID, UUID, UUID]:
    suffix = uuid4().hex[:12]
    owner = User(
        email=f"session-lock-{suffix}@example.com",
        username=f"session_{suffix}",
        first_name="Session",
        last_name="Owner",
        password_hash="not-a-real-hash",
    )
    chest = MuscleGroup(code=f"chest_{suffix}", names={"en": "Chest"}, sort_order=0)
    planned = Exercise(
        owner=owner,
        names={"en": "Push-up"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=chest, role="primary")],
    )
    candidate = Exercise(owner=owner, names={"en": "Bench press"})
    template = WorkoutTemplate(
        user=owner,
        name="Push day",
        exercises=[
            WorkoutTemplateExercise(
                exercise=planned,
                position=0,
                sets=[
                    WorkoutTemplateSet(position=0, set_type="working", target_reps=8)
                ],
            )
        ],
    )
    async with postgres_sessions() as session:
        session.add_all([template, candidate])
        await session.commit()
    return owner.id, template.id, planned.id, candidate.id


async def test_start_waits_for_template_edit_and_copies_committed_plan(
    postgres_sessions: async_sessionmaker[AsyncSession],
    plan: tuple[UUID, UUID, UUID, UUID],
) -> None:
    owner_id, template_id, _, _ = plan
    async with postgres_sessions() as blocker, postgres_sessions() as writer:
        writer_pid = await writer.scalar(select(func.pg_backend_pid()))
        assert isinstance(writer_pid, int)
        await blocker.execute(
            select(WorkoutTemplate.id)
            .where(WorkoutTemplate.id == template_id)
            .with_for_update()
        )
        await blocker.execute(
            update(WorkoutTemplateSet)
            .where(
                WorkoutTemplateSet.template_exercise_id.in_(
                    select(WorkoutTemplateExercise.id).where(
                        WorkoutTemplateExercise.template_id == template_id
                    )
                )
            )
            .values(target_reps=12)
        )

        workout = await commit_while_blocked(
            blocker,
            writer_pid,
            service.start_workout_session(
                writer,
                user_id=owner_id,
                data=WorkoutSessionCreate(template_id=template_id),
            ),
        )
        assert workout.exercises[0].sets[0].planned_reps == 12


async def test_start_waits_for_catalog_edit_and_snapshots_committed_exercise(
    postgres_sessions: async_sessionmaker[AsyncSession],
    plan: tuple[UUID, UUID, UUID, UUID],
) -> None:
    owner_id, template_id, planned_id, _ = plan
    async with postgres_sessions() as blocker, postgres_sessions() as writer:
        cached_template = await get_workout_template_by_id(
            writer, template_id=template_id, user_id=owner_id
        )
        assert cached_template is not None
        assert cached_template.exercises[0].exercise.names == {"en": "Push-up"}
        writer_pid = await writer.scalar(select(func.pg_backend_pid()))
        assert isinstance(writer_pid, int)

        await blocker.execute(
            update(Exercise)
            .where(Exercise.id == planned_id)
            .values(names={"en": "Paused push-up"}, archived_at=datetime.now(UTC))
        )
        await blocker.execute(
            update(ExerciseMuscleGroup)
            .where(ExerciseMuscleGroup.exercise_id == planned_id)
            .values(role="secondary")
        )

        workout = await commit_while_blocked(
            blocker,
            writer_pid,
            service.start_workout_session(
                writer,
                user_id=owner_id,
                data=WorkoutSessionCreate(template_id=template_id),
            ),
        )
        exercise = WorkoutSessionRead.model_validate(workout).exercises[0]
        assert exercise.exercise_id == planned_id
        assert exercise.exercise_snapshot.names == {"en": "Paused push-up"}
        assert exercise.exercise_snapshot.muscle_targets[0].role == "secondary"


@pytest.mark.parametrize("operation", ["add", "replace"])
async def test_session_edit_waits_for_archive_and_preserves_existing_exercises(
    postgres_sessions: async_sessionmaker[AsyncSession],
    plan: tuple[UUID, UUID, UUID, UUID],
    operation: str,
) -> None:
    owner_id, template_id, _, candidate_id = plan
    async with postgres_sessions() as blocker, postgres_sessions() as writer:
        workout = await service.start_workout_session(
            writer, user_id=owner_id, data=WorkoutSessionCreate(template_id=template_id)
        )
        original = WorkoutSessionRead.model_validate(workout)
        cached_candidate = await writer.get(Exercise, candidate_id)
        assert cached_candidate is not None and cached_candidate.archived_at is None
        writer_pid = await writer.scalar(select(func.pg_backend_pid()))
        assert isinstance(writer_pid, int)
        await blocker.execute(
            update(Exercise)
            .where(Exercise.id == candidate_id)
            .values(archived_at=datetime.now(UTC))
        )

        data = WorkoutSessionExerciseCreate(
            exercise_id=candidate_id, sets=[WorkoutSessionSetCreate()]
        )
        if operation == "add":
            write = service.add_workout_session_exercise(
                writer, user_id=owner_id, session_id=original.id, data=data
            )
        else:
            write = service.replace_workout_session_exercise(
                writer,
                user_id=owner_id,
                session_id=original.id,
                exercise_id=original.exercises[0].id,
                data=data,
            )

        with pytest.raises(UnavailableExercisesError) as error:
            await commit_while_blocked(blocker, writer_pid, write)
        assert error.value.exercise_ids == {candidate_id}
        stored = await service.get_workout_session(
            blocker, user_id=owner_id, session_id=original.id
        )
        assert WorkoutSessionRead.model_validate(stored) == original
