from datetime import UTC, datetime
from uuid import uuid4

import pytest
import pytest_asyncio
from app.db.models import Exercise, ExerciseMuscleGroup, MuscleGroup, User
from app.repositories import exercise as exercise_repository
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession


@pytest_asyncio.fixture
async def catalog_owner(
    db_session: AsyncSession,
) -> tuple[User, MuscleGroup, MuscleGroup]:
    owner = User(
        email="exercise-repository@example.com",
        username="exercise_repository",
        first_name="Exercise",
        last_name="Owner",
        password_hash="not-a-real-password-hash",
    )
    chest = MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0)
    upper = MuscleGroup(
        code="chest_upper", names={"en": "Upper chest"}, parent=chest, sort_order=0
    )
    triceps = MuscleGroup(code="triceps", names={"en": "Triceps"}, sort_order=4)
    db_session.add_all([owner, upper, triceps])
    await db_session.commit()
    return owner, upper, triceps


@pytest.mark.asyncio
async def test_create_custom_exercise_persists_owner_and_target_roles(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, upper, triceps = catalog_owner
    owner_id = owner.id
    created = await exercise_repository.create_custom_exercise(
        db_session,
        owner_user_id=owner_id,
        names={"uk": "Мій жим"},
        muscle_targets=[
            ExerciseMuscleGroup(muscle_group=upper, role="primary"),
            ExerciseMuscleGroup(muscle_group=triceps, role="secondary"),
        ],
    )
    exercise_id = created.id
    assert exercise_id is not None
    await db_session.commit()
    db_session.expunge_all()

    saved = (
        await db_session.scalars(select(Exercise).where(Exercise.id == exercise_id))
    ).one()

    assert saved.owner_user_id == owner_id
    assert saved.names == {"uk": "Мій жим"}
    assert saved.code is None
    assert saved.archived_at is None
    assert saved.created_at is not None
    assert saved.updated_at is not None
    assert {
        target.muscle_group_code: target.role for target in saved.muscle_targets
    } == {"chest_upper": "primary", "triceps": "secondary"}


@pytest.mark.asyncio
async def test_create_custom_exercise_does_not_commit_callers_transaction(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, upper, _ = catalog_owner
    created = await exercise_repository.create_custom_exercise(
        db_session,
        owner_user_id=owner.id,
        names={"en": "Temporary press"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=upper, role="primary")],
    )
    exercise_id = created.id

    await db_session.rollback()

    assert await db_session.get(Exercise, exercise_id) is None
    assert (
        await db_session.scalar(select(func.count()).select_from(ExerciseMuscleGroup))
        == 0
    )
    assert await db_session.scalar(select(func.count()).select_from(MuscleGroup)) == 3
    assert await db_session.scalar(select(func.count()).select_from(User)) == 1


@pytest.mark.asyncio
async def test_create_custom_exercise_failure_can_be_rolled_back_without_partial_data(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, upper, triceps = catalog_owner

    with pytest.raises(IntegrityError):
        await exercise_repository.create_custom_exercise(
            db_session,
            owner_user_id=owner.id,
            names={"en": "Invalid press"},
            muscle_targets=[
                ExerciseMuscleGroup(muscle_group=upper, role="primary"),
                ExerciseMuscleGroup(muscle_group=triceps, role="invalid"),
            ],
        )
    await db_session.rollback()

    assert await db_session.scalar(select(func.count()).select_from(Exercise)) == 0
    assert (
        await db_session.scalar(select(func.count()).select_from(ExerciseMuscleGroup))
        == 0
    )
    assert await db_session.scalar(select(func.count()).select_from(MuscleGroup)) == 3


@pytest.mark.asyncio
async def test_catalog_lists_only_active_system_and_owned_exercises(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, _, _ = catalog_owner
    other = User(
        email="other-exercise-owner@example.com",
        username="other_exercise_owner",
        first_name="Other",
        last_name="Owner",
        password_hash="not-a-real-password-hash",
    )
    system = Exercise(code="bench_press", names={"en": "Bench press"})
    own = Exercise(owner=owner, names={"en": "My press"})
    archived = Exercise(
        owner=owner,
        names={"en": "Archived press"},
        archived_at=datetime.now(UTC),
    )
    private = Exercise(owner=other, names={"en": "Private press"})
    db_session.add_all([system, own, archived, private])
    await db_session.commit()

    visible = await exercise_repository.list_visible_exercises(db_session, owner.id)

    assert {exercise.id for exercise in visible} == {system.id, own.id}


@pytest.mark.asyncio
async def test_catalog_loads_target_and_parent_without_a_live_session(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, upper, _ = catalog_owner
    owner_id = owner.id
    db_session.add(
        Exercise(
            code="incline_press",
            names={"en": "Incline press"},
            muscle_targets=[ExerciseMuscleGroup(muscle_group=upper, role="primary")],
        )
    )
    await db_session.commit()
    db_session.expunge_all()

    visible = await exercise_repository.list_visible_exercises(db_session, owner_id)
    db_session.expunge_all()

    assert len(visible) == 1
    (target,) = visible[0].muscle_targets
    assert target.role == "primary"
    assert target.muscle_group.code == "chest_upper"
    assert target.muscle_group.parent is not None
    assert target.muscle_group.parent.names == {"en": "Chest"}


@pytest.mark.asyncio
async def test_lookup_by_ids_keeps_archived_owned_exercise_and_loads_its_parent(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, upper, _ = catalog_owner
    other = User(
        email="other-exercise-owner@example.com",
        username="other_exercise_owner",
        first_name="Other",
        last_name="Owner",
        password_hash="not-a-real-password-hash",
    )
    system = Exercise(code="bench_press", names={"en": "Bench press"})
    archived = Exercise(
        owner=owner,
        names={"en": "Archived press"},
        archived_at=datetime.now(UTC),
        muscle_targets=[ExerciseMuscleGroup(muscle_group=upper, role="primary")],
    )
    private = Exercise(owner=other, names={"en": "Private press"})
    unrequested = Exercise(owner=owner, names={"en": "Unrequested press"})
    db_session.add_all([system, archived, private, unrequested])
    await db_session.commit()
    owner_id = owner.id
    system_id, archived_id, private_id = system.id, archived.id, private.id
    db_session.expunge_all()

    visible = await exercise_repository.get_visible_exercises_by_ids(
        db_session,
        user_id=owner_id,
        exercise_ids={system_id, archived_id, private_id, uuid4()},
    )
    db_session.expunge_all()

    assert [exercise.id for exercise in visible] == sorted([system_id, archived_id])
    saved = next(exercise for exercise in visible if exercise.id == archived_id)
    assert saved.archived_at is not None
    (target,) = saved.muscle_targets
    assert target.role == "primary"
    assert target.muscle_group.parent is not None
    assert target.muscle_group.parent.code == "chest"


@pytest.mark.asyncio
async def test_lookup_selectable_exercises_returns_only_requested_active_visible_ids(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, _, _ = catalog_owner
    other = User(
        email="other-exercise-owner@example.com",
        username="other_exercise_owner",
        first_name="Other",
        last_name="Owner",
        password_hash="not-a-real-password-hash",
    )
    system = Exercise(code="bench_press", names={"en": "Bench press"})
    own = Exercise(owner=owner, names={"en": "My press"})
    archived = Exercise(
        owner=owner,
        names={"en": "Archived press"},
        archived_at=datetime.now(UTC),
    )
    private = Exercise(owner=other, names={"en": "Private press"})
    unrequested = Exercise(owner=owner, names={"en": "Unrequested press"})
    db_session.add_all([system, own, archived, private, unrequested])
    await db_session.commit()

    selectable = await exercise_repository.get_selectable_exercises_by_ids(
        db_session,
        user_id=owner.id,
        exercise_ids={system.id, own.id, archived.id, private.id, uuid4()},
    )

    assert [exercise.id for exercise in selectable] == sorted([system.id, own.id])


@pytest.mark.asyncio
async def test_lookup_single_exercise_respects_visibility_and_includes_archived(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, _, _ = catalog_owner
    system = Exercise(code="bench_press", names={"en": "Bench press"})
    archived = Exercise(
        owner=owner,
        names={"en": "Archived press"},
        archived_at=datetime.now(UTC),
    )
    db_session.add_all([system, archived])
    await db_session.commit()
    owner_id, system_id, archived_id = owner.id, system.id, archived.id
    db_session.expunge_all()

    lookup = exercise_repository.get_visible_exercise_by_id
    found_system = await lookup(db_session, user_id=owner_id, exercise_id=system_id)
    found_archived = await lookup(db_session, user_id=owner_id, exercise_id=archived_id)

    assert found_system is not None and found_system.id == system_id
    assert found_archived is not None and found_archived.archived_at is not None
    assert await lookup(db_session, user_id=uuid4(), exercise_id=archived_id) is None
    assert await lookup(db_session, user_id=owner_id, exercise_id=uuid4()) is None


@pytest.mark.asyncio
async def test_lookup_for_update_refreshes_archive_state_already_in_session(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, _, _ = catalog_owner
    exercise = Exercise(owner=owner, names={"en": "My press"})
    db_session.add(exercise)
    await db_session.commit()

    # A Core update leaves the previously loaded ORM object's state stale.
    table = Exercise.__table__
    await db_session.execute(
        table.update()
        .where(table.c.id == exercise.id)
        .values(archived_at=datetime.now(UTC))
    )
    assert exercise.archived_at is None

    found = await exercise_repository.get_visible_exercise_by_id(
        db_session,
        user_id=owner.id,
        exercise_id=exercise.id,
        for_update=True,
    )

    assert found is not None
    assert found.archived_at is not None


@pytest.mark.asyncio
async def test_replace_exercise_muscle_targets_persists_role_changes_and_timestamp(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, upper, triceps = catalog_owner
    back = MuscleGroup(code="back", names={"en": "Back"}, sort_order=1)
    previous_update = datetime(2020, 1, 1, tzinfo=UTC)
    exercise = Exercise(
        owner=owner,
        names={"en": "My press"},
        updated_at=previous_update,
        muscle_targets=[
            ExerciseMuscleGroup(muscle_group=upper, role="primary"),
            ExerciseMuscleGroup(muscle_group=triceps, role="secondary"),
        ],
    )
    db_session.add_all([exercise, back])
    await db_session.commit()
    exercise_id = exercise.id

    await exercise_repository.replace_exercise_muscle_targets(
        db_session,
        exercise=exercise,
        muscle_targets=[(upper, "secondary"), (back, "primary")],
    )
    await db_session.commit()
    db_session.expunge_all()

    saved = await db_session.get(Exercise, exercise_id)
    assert saved is not None
    assert {
        target.muscle_group_code: target.role for target in saved.muscle_targets
    } == {
        "chest_upper": "secondary",
        "back": "primary",
    }
    assert saved.updated_at.replace(tzinfo=UTC) > previous_update
    assert await db_session.get(MuscleGroup, "triceps") is not None


@pytest.mark.asyncio
async def test_replace_exercise_muscle_targets_can_be_rolled_back(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, upper, triceps = catalog_owner
    exercise = Exercise(
        owner=owner,
        names={"en": "My press"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=upper, role="primary")],
    )
    db_session.add(exercise)
    await db_session.commit()
    exercise_id = exercise.id

    await exercise_repository.replace_exercise_muscle_targets(
        db_session,
        exercise=exercise,
        muscle_targets=[(triceps, "primary")],
    )
    await db_session.rollback()
    db_session.expunge_all()

    saved = await db_session.get(Exercise, exercise_id)
    assert saved is not None
    assert [
        (target.muscle_group_code, target.role) for target in saved.muscle_targets
    ] == [
        ("chest_upper", "primary"),
    ]


@pytest.mark.asyncio
async def test_archive_exercise_keeps_identity_and_targets_and_hides_it_from_catalog(
    db_session: AsyncSession,
    catalog_owner: tuple[User, MuscleGroup, MuscleGroup],
) -> None:
    owner, upper, _ = catalog_owner
    archived_at = datetime(2026, 10, 14, 12, tzinfo=UTC)
    exercise = Exercise(
        owner=owner,
        names={"en": "My press"},
        updated_at=datetime(2020, 1, 1, tzinfo=UTC),
        muscle_targets=[ExerciseMuscleGroup(muscle_group=upper, role="primary")],
    )
    db_session.add(exercise)
    await db_session.commit()
    owner_id, exercise_id = owner.id, exercise.id

    await exercise_repository.archive_exercise(
        db_session, exercise=exercise, archived_at=archived_at
    )
    await db_session.commit()
    db_session.expunge_all()

    assert await exercise_repository.list_visible_exercises(db_session, owner_id) == []
    saved = await exercise_repository.get_visible_exercise_by_id(
        db_session, user_id=owner_id, exercise_id=exercise_id
    )
    assert saved is not None
    assert saved.id == exercise_id
    assert saved.owner_user_id == owner_id
    assert saved.names == {"en": "My press"}
    assert saved.archived_at is not None
    assert saved.archived_at.replace(tzinfo=UTC) == archived_at
    assert saved.updated_at.replace(tzinfo=UTC) == archived_at
    (target,) = saved.muscle_targets
    assert (target.muscle_group_code, target.role) == ("chest_upper", "primary")
