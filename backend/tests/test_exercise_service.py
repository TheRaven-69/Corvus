from datetime import UTC, datetime
from uuid import uuid4

import pytest
import pytest_asyncio
from app.db.models import Exercise, ExerciseMuscleGroup, MuscleGroup, User
from app.schemas.exercise import ExerciseCopy, ExerciseCreate, ExerciseUpdate
from app.services import exercise as exercise_service
from app.services.exceptions import ExerciseServiceError, UnknownMuscleGroupsError
from app.services.exceptions.exercise import ExerciseNotFoundError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_create_custom_exercise_persists_data(
    db_session: AsyncSession,
) -> None:
    user = User(
        email="owner@example.com",
        username="owner",
        first_name="Exercise",
        last_name="Owner",
        password_hash="not-a-real-hash",
    )
    chest = MuscleGroup(
        code="chest",
        names={"en": "Chest", "uk": "Груди"},
        sort_order=0,
    )
    upper = MuscleGroup(
        code="chest_upper",
        names={"en": "Upper chest"},
        parent=chest,
        sort_order=0,
    )
    middle = MuscleGroup(
        code="chest_middle",
        names={"en": "Middle chest"},
        parent=chest,
        sort_order=1,
    )

    db_session.add_all([user, upper, middle])
    await db_session.commit()

    created_exercise = await exercise_service.create_custom_exercise(
        db_session,
        user_id=user.id,
        data=ExerciseCreate(
            name="  Жим гантелей  ",
            locale="uk",
            muscle_targets=[
                {"code": "chest_upper", "role": "primary"},
                {"code": "chest_middle", "role": "secondary"},
            ],
        ),
    )
    exercise_id, user_id = created_exercise.id, user.id
    db_session.expunge_all()

    stored_exercise = (
        await db_session.scalars(
            select(Exercise).where(
                Exercise.id == exercise_id,
            )
        )
    ).one()

    assert stored_exercise.owner_user_id == user_id
    assert stored_exercise.code is None
    assert stored_exercise.names == {
        "uk": "Жим гантелей",
    }
    assert {
        target.muscle_group_code: target.role
        for target in stored_exercise.muscle_targets
    } == {
        "chest_upper": "primary",
        "chest_middle": "secondary",
    }


@pytest.mark.asyncio
async def test_create_custom_exercise_rejects_unknown_groups(
    db_session: AsyncSession,
) -> None:
    user = User(
        email="owner@example.com",
        username="owner",
        first_name="Exercise",
        last_name="Owner",
        password_hash="not-a-real-hash",
    )
    chest = MuscleGroup(
        code="chest",
        names={"en": "Chest", "uk": "Груди"},
        sort_order=0,
    )

    db_session.add_all([user, chest])
    await db_session.commit()

    with pytest.raises(
        UnknownMuscleGroupsError,
    ) as error_info:
        await exercise_service.create_custom_exercise(
            db_session,
            user_id=user.id,
            data=ExerciseCreate(
                name="Політ",
                locale="uk",
                muscle_targets=[
                    {"code": "chest", "role": "primary"},
                    {"code": "wings", "role": "secondary"},
                ],
            ),
        )

    stored_exercises = (
        await db_session.scalars(
            select(Exercise),
        )
    ).all()

    assert error_info.value.codes == ["wings"]
    assert stored_exercises == []


@pytest.mark.asyncio
async def test_create_custom_exercise_rejects_group_and_its_subgroup(
    db_session: AsyncSession,
) -> None:
    owner = User(
        email="owner@example.com",
        username="owner",
        first_name="Exercise",
        last_name="Owner",
        password_hash="not-a-real-hash",
    )
    chest = MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0)
    upper = MuscleGroup(
        code="chest_upper", names={"en": "Upper chest"}, parent=chest, sort_order=0
    )
    db_session.add_all([owner, upper])
    await db_session.commit()

    with pytest.raises(ExerciseServiceError, match=r"\bchest\b.*\bchest_upper\b"):
        await exercise_service.create_custom_exercise(
            db_session,
            user_id=owner.id,
            data=ExerciseCreate(
                name="Incline press",
                locale="en",
                muscle_targets=[
                    {"code": "chest_upper", "role": "primary"},
                    {"code": "chest", "role": "secondary"},
                ],
            ),
        )

    assert list(await db_session.scalars(select(Exercise))) == []


@pytest.mark.asyncio
async def test_list_visible_exercises_hides_other_users_exercises(
    db_session: AsyncSession,
) -> None:
    current_user = User(
        email="current@example.com",
        username="current",
        first_name="Current",
        last_name="User",
        password_hash="not-a-real-hash",
    )
    other_user = User(
        email="other@example.com",
        username="other",
        first_name="Other",
        last_name="User",
        password_hash="not-a-real-hash",
    )
    chest = MuscleGroup(
        code="chest",
        names={"en": "Chest", "uk": "Груди"},
        sort_order=0,
    )

    system_exercise = Exercise(
        code="barbell_bench_press",
        names={
            "en": "Barbell bench press",
            "uk": "Жим штанги лежачи",
        },
        muscle_targets=[ExerciseMuscleGroup(muscle_group=chest, role="primary")],
    )
    own_exercise = Exercise(
        owner=current_user,
        code=None,
        names={"uk": "Моя вправа"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=chest, role="primary")],
    )
    other_users_exercise = Exercise(
        owner=other_user,
        code=None,
        names={"uk": "Чужа вправа"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=chest, role="primary")],
    )

    db_session.add_all(
        [
            current_user,
            other_user,
            chest,
            system_exercise,
            own_exercise,
            other_users_exercise,
        ]
    )
    await db_session.commit()

    visible_exercises = await exercise_service.list_visible_exercises(
        db_session,
        current_user.id,
    )

    visible_ids = {exercise.id for exercise in visible_exercises}

    assert visible_ids == {
        system_exercise.id,
        own_exercise.id,
    }
    assert other_users_exercise.id not in visible_ids


@pytest_asyncio.fixture
async def editable_exercise(db_session: AsyncSession) -> Exercise:
    owner = User(
        email="edit-owner@example.com",
        username="edit_owner",
        first_name="Exercise",
        last_name="Owner",
        password_hash="not-a-real-hash",
    )
    chest = MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0)
    triceps = MuscleGroup(code="triceps", names={"en": "Triceps"}, sort_order=4)
    exercise = Exercise(
        owner=owner,
        names={"en": "My press", "uk": "Мій жим"},
        updated_at=datetime(2020, 1, 1, tzinfo=UTC),
        muscle_targets=[ExerciseMuscleGroup(muscle_group=chest, role="primary")],
    )
    db_session.add_all([exercise, triceps])
    await db_session.commit()
    return exercise


@pytest.mark.asyncio
@pytest.mark.parametrize("fields", ["name", "targets", "both"])
async def test_update_custom_exercise_saves_only_supplied_fields(
    db_session: AsyncSession,
    editable_exercise: Exercise,
    fields: str,
) -> None:
    owner_id = editable_exercise.owner_user_id
    assert owner_id is not None
    exercise_id = editable_exercise.id
    previous_update = editable_exercise.updated_at
    payload: dict[str, object] = {}
    if fields != "targets":
        payload.update(name="  Вузький жим  ", locale="uk")
    if fields != "name":
        payload["muscle_targets"] = [
            {"code": "triceps", "role": "primary"},
            {"code": "chest", "role": "secondary"},
        ]

    updated = await exercise_service.update_custom_exercise(
        db_session,
        user_id=owner_id,
        exercise_id=exercise_id,
        data=ExerciseUpdate.model_validate(payload),
    )
    assert updated.id == exercise_id
    db_session.expunge_all()

    saved = await db_session.get(Exercise, exercise_id)
    assert saved is not None
    assert saved.names == {
        "en": "My press",
        "uk": "Мій жим" if fields == "targets" else "Вузький жим",
    }
    expected_roles = (
        {"chest": "primary"}
        if fields == "name"
        else {"chest": "secondary", "triceps": "primary"}
    )
    assert {
        target.muscle_group_code: target.role for target in saved.muscle_targets
    } == expected_roles
    assert saved.updated_at.replace(tzinfo=UTC) > previous_update


@pytest.mark.asyncio
async def test_update_custom_exercise_with_unknown_target_leaves_exercise_unchanged(
    db_session: AsyncSession,
    editable_exercise: Exercise,
) -> None:
    owner_id = editable_exercise.owner_user_id
    assert owner_id is not None
    exercise_id = editable_exercise.id
    previous_update = editable_exercise.updated_at

    with pytest.raises(UnknownMuscleGroupsError, match="missing"):
        await exercise_service.update_custom_exercise(
            db_session,
            user_id=owner_id,
            exercise_id=exercise_id,
            data=ExerciseUpdate.model_validate(
                {
                    "name": "New name",
                    "locale": "en",
                    "muscle_targets": [{"code": "missing", "role": "primary"}],
                }
            ),
        )
    db_session.expunge_all()

    saved = await db_session.get(Exercise, exercise_id)
    assert saved is not None
    assert saved.names == {"en": "My press", "uk": "Мій жим"}
    assert saved.updated_at.replace(tzinfo=UTC) == previous_update
    (target,) = saved.muscle_targets
    assert (target.muscle_group_code, target.role) == ("chest", "primary")


@pytest_asyncio.fixture
async def system_exercise_to_copy(
    db_session: AsyncSession, editable_exercise: Exercise
) -> Exercise:
    chest = editable_exercise.muscle_targets[0].muscle_group
    triceps = await db_session.get(MuscleGroup, "triceps")
    assert triceps is not None
    source = Exercise(
        code="bench_press",
        names={"en": "Bench press", "uk": "Жим лежачи"},
        muscle_targets=[
            ExerciseMuscleGroup(muscle_group=chest, role="primary"),
            ExerciseMuscleGroup(muscle_group=triceps, role="secondary"),
        ],
    )
    db_session.add(source)
    await db_session.commit()
    return source


@pytest.mark.asyncio
@pytest.mark.parametrize("override", [False, True])
async def test_copy_system_exercise_persists_independent_copy(
    db_session: AsyncSession,
    editable_exercise: Exercise,
    system_exercise_to_copy: Exercise,
    override: bool,
) -> None:
    owner_id = editable_exercise.owner_user_id
    assert owner_id is not None
    source_id = system_exercise_to_copy.id
    data = ExerciseCopy.model_validate(
        {
            "name": "  Мій вузький жим  ",
            "locale": "uk",
            "muscle_targets": [{"code": "triceps", "role": "primary"}],
        }
        if override
        else {}
    )
    db_session.expunge_all()

    copied = await exercise_service.copy_system_exercise(
        db_session, user_id=owner_id, exercise_id=source_id, data=data
    )

    copy_id = copied.id
    assert copy_id != source_id
    db_session.expunge_all()
    saved = await db_session.get(Exercise, copy_id)
    original = await db_session.get(Exercise, source_id)
    assert saved is not None and original is not None
    assert saved.owner_user_id == owner_id
    assert saved.code is None and saved.archived_at is None
    assert saved.names == {
        "en": "Bench press",
        "uk": "Мій вузький жим" if override else "Жим лежачи",
    }
    assert {
        target.muscle_group_code: target.role for target in saved.muscle_targets
    } == (
        {"triceps": "primary"}
        if override
        else {"chest": "primary", "triceps": "secondary"}
    )
    assert {target.exercise_id for target in saved.muscle_targets} == {copy_id}
    assert original.owner_user_id is None and original.code == "bench_press"
    assert original.names == {"en": "Bench press", "uk": "Жим лежачи"}
    assert {
        target.muscle_group_code: target.role for target in original.muscle_targets
    } == {"chest": "primary", "triceps": "secondary"}


@pytest.mark.asyncio
@pytest.mark.parametrize("source", ["own", "other", "missing"])
async def test_copy_system_exercise_rejects_non_system_or_unavailable_sources(
    db_session: AsyncSession,
    editable_exercise: Exercise,
    source: str,
) -> None:
    owner_id = editable_exercise.owner_user_id
    assert owner_id is not None
    if source == "other":
        requester = User(
            email="requester@example.com",
            username="requester",
            first_name="Copy",
            last_name="Requester",
            password_hash="not-a-real-password-hash",
        )
        db_session.add(requester)
        await db_session.commit()
        owner_id = requester.id

    exercise_id = editable_exercise.id if source != "missing" else uuid4()
    expected_error = ExerciseServiceError if source == "own" else ExerciseNotFoundError
    message = (
        "Only system exercises can be copied"
        if source == "own"
        else "Exercise not found"
    )

    with pytest.raises(expected_error, match=message):
        await exercise_service.copy_system_exercise(
            db_session, user_id=owner_id, exercise_id=exercise_id, data=ExerciseCopy()
        )

    assert len(list(await db_session.scalars(select(Exercise.id)))) == 1


@pytest.mark.parametrize("operation", ["create", "update", "copy", "archive"])
@pytest.mark.asyncio
async def test_exercise_write_rolls_back_after_commit_failure(
    db_session: AsyncSession,
    editable_exercise: Exercise,
    system_exercise_to_copy: Exercise,
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
) -> None:
    owner_id = editable_exercise.owner_user_id
    assert owner_id is not None
    own_id, system_id = editable_exercise.id, system_exercise_to_copy.id

    async def read_catalog() -> dict:
        db_session.expunge_all()
        rows = await db_session.scalars(select(Exercise))
        return {
            item.id: (
                item.owner_user_id,
                item.code,
                dict(item.names),
                item.created_at,
                item.updated_at,
                item.archived_at,
                {link.muscle_group_code: link.role for link in item.muscle_targets},
            )
            for item in rows
        }

    before = await read_catalog()

    async def fail_commit() -> None:
        raise RuntimeError("Simulated commit failure")

    monkeypatch.setattr(db_session, "commit", fail_commit)
    targets = [{"code": "triceps", "role": "primary"}]
    with pytest.raises(RuntimeError, match="Simulated commit failure"):
        if operation == "create":
            await exercise_service.create_custom_exercise(
                db_session,
                user_id=owner_id,
                data=ExerciseCreate(name="New", locale="en", muscle_targets=targets),
            )
        elif operation == "update":
            await exercise_service.update_custom_exercise(
                db_session,
                user_id=owner_id,
                exercise_id=own_id,
                data=ExerciseUpdate(
                    name="Changed", locale="en", muscle_targets=targets
                ),
            )
        elif operation == "copy":
            await exercise_service.copy_system_exercise(
                db_session,
                user_id=owner_id,
                exercise_id=system_id,
                data=ExerciseCopy(),
            )
        else:
            await exercise_service.archive_custom_exercise(
                db_session,
                user_id=owner_id,
                exercise_id=own_id,
            )

    assert await read_catalog() == before
