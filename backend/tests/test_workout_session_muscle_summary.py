from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

import pytest
from app.db.models import WorkoutSession, WorkoutSessionExercise, WorkoutSessionSet
from app.schemas.exercise import MuscleGroupParentRead, MuscleTargetRead
from app.services.workout_session import build_workout_session_muscle_summary


def build_target(
    code: str,
    role: Literal["primary", "secondary"] = "primary",
    *,
    names: dict[str, str] | None = None,
    order: int = 0,
    parent: MuscleGroupParentRead | None = None,
) -> MuscleTargetRead:
    return MuscleTargetRead(
        code=code,
        names=names if names is not None else {"en": code},
        role=role,
        sort_order=order,
        parent=parent,
    )


def build_exercise(
    position: int,
    targets: list[MuscleTargetRead],
    sets: list[tuple[str, str]],
    exercise_id: UUID | None = None,
) -> WorkoutSessionExercise:
    return WorkoutSessionExercise(
        exercise_id=exercise_id,
        position=position,
        exercise_snapshot={
            "names": {"en": "Exercise"},
            "muscle_targets": [target.model_dump(mode="json") for target in targets],
        },
        sets=[
            WorkoutSessionSet(
                position=index,
                set_type=set_type,
                status=status,
                actual_reps=8 if status == "completed" else None,
                completed_at=datetime.now(UTC) if status == "completed" else None,
            )
            for index, (set_type, status) in enumerate(sets)
        ],
    )


def build_workout(*exercises: WorkoutSessionExercise) -> WorkoutSession:
    return WorkoutSession(
        id=uuid4(),
        user_id=uuid4(),
        name="Workout",
        status="completed",
        exercises=list(exercises),
    )


@pytest.mark.parametrize(
    ("front_role", "side_role", "root_counts"),
    [
        ("primary", "primary", (1, 0)),
        ("primary", "secondary", (1, 0)),
        ("secondary", "primary", (1, 0)),
        ("secondary", "secondary", (0, 1)),
    ],
)
def test_summary_counts_each_root_once_with_primary_precedence(
    front_role: Literal["primary", "secondary"],
    side_role: Literal["primary", "secondary"],
    root_counts: tuple[int, int],
) -> None:
    shoulders = MuscleGroupParentRead(
        code="shoulders", names={"en": "Shoulders"}, sort_order=2
    )
    workout = build_workout(
        build_exercise(
            0,
            [
                build_target("shoulders_front", front_role, parent=shoulders),
                build_target("shoulders_side", side_role, order=1, parent=shoulders),
                build_target("chest"),
            ],
            [("working", "completed")],
        )
    )
    result = build_workout_session_muscle_summary(workout)
    assert result.session_id == workout.id
    assert result.total_working_sets == 1
    assert [group.code for group in result.groups] == ["chest", "shoulders"]
    chest, shoulder_group = result.groups
    assert (chest.primary_sets, chest.secondary_sets) == (1, 0)
    assert (shoulder_group.primary_sets, shoulder_group.secondary_sets) == root_counts
    assert shoulder_group.unspecified_primary_sets == 0
    assert shoulder_group.unspecified_secondary_sets == 0
    assert [region.code for region in shoulder_group.regions] == [
        "shoulders_front",
        "shoulders_side",
    ]
    for region, role in zip(
        shoulder_group.regions, (front_role, side_role), strict=True
    ):
        assert region.primary_sets == (role == "primary")
        assert region.secondary_sets == (role == "secondary")


def test_summary_counts_direct_root_targets_as_unspecified() -> None:
    workout = build_workout(
        build_exercise(
            0,
            [build_target("chest"), build_target("shoulders", "secondary", order=1)],
            [("working", "completed")],
        )
    )
    result = build_workout_session_muscle_summary(workout)
    chest, shoulders = result.groups
    assert (chest.primary_sets, chest.unspecified_primary_sets) == (1, 1)
    assert (shoulders.secondary_sets, shoulders.unspecified_secondary_sets) == (1, 1)
    assert chest.regions == shoulders.regions == []


def test_summary_aggregates_repeated_exercises_and_counts_only_completed_working_sets() -> (
    None
):
    chest = MuscleGroupParentRead(code="chest", names={"en": "Chest"}, sort_order=0)
    targets = [
        build_target("chest_upper", parent=chest),
        build_target("triceps", "secondary", order=1),
    ]
    exercise_id = uuid4()
    workout = build_workout(
        build_exercise(
            0,
            targets,
            [
                ("working", "completed"),
                ("warmup", "completed"),
                ("working", "pending"),
                ("working", "skipped"),
                ("working", "completed"),
            ],
            exercise_id,
        ),
        build_exercise(1, targets, [("working", "completed")], exercise_id),
        build_exercise(
            2,
            [build_target("chest", "secondary"), build_target("triceps", order=1)],
            [("working", "completed")],
        ),
    )
    result = build_workout_session_muscle_summary(workout)
    chest_summary, triceps_summary = result.groups
    assert result.total_working_sets == 4
    assert (chest_summary.primary_sets, chest_summary.secondary_sets) == (3, 1)
    assert chest_summary.unspecified_primary_sets == 0
    assert chest_summary.unspecified_secondary_sets == 1
    assert len(chest_summary.regions) == 1
    assert (
        chest_summary.regions[0].primary_sets,
        chest_summary.regions[0].secondary_sets,
    ) == (3, 0)
    assert (triceps_summary.primary_sets, triceps_summary.secondary_sets) == (1, 3)


def test_summary_omits_zero_count_groups_and_regions() -> None:
    shoulders = MuscleGroupParentRead(
        code="shoulders", names={"en": "Shoulders"}, sort_order=2
    )
    workout = build_workout(
        build_exercise(
            0,
            [build_target("shoulders_front", parent=shoulders), build_target("back")],
            [("warmup", "completed")],
        ),
        build_exercise(
            1,
            [build_target("shoulders_side", parent=shoulders)],
            [("working", "completed")],
        ),
    )
    result = build_workout_session_muscle_summary(workout)
    assert result.total_working_sets == 1
    assert [group.code for group in result.groups] == ["shoulders"]
    assert [region.code for region in result.groups[0].regions] == ["shoulders_side"]


def test_summary_is_empty_for_warmup_only_session() -> None:
    workout = build_workout(
        build_exercise(
            0,
            [build_target("chest")],
            [("warmup", "completed"), ("working", "skipped")],
        ),
    )
    result = build_workout_session_muscle_summary(workout)
    assert result.total_working_sets == 0
    assert result.groups == []


def test_summary_uses_first_snapshot_metadata_in_position_order() -> None:
    old_parent = MuscleGroupParentRead(
        code="shoulders", names={"en": "Old shoulders"}, sort_order=1
    )
    new_parent = MuscleGroupParentRead(
        code="shoulders", names={"en": "New shoulders"}, sort_order=9
    )
    first = build_exercise(
        0,
        [
            build_target(
                "shoulders_front", names={"en": "Old front"}, parent=old_parent, order=2
            )
        ],
        [("warmup", "completed")],
    )
    second = build_exercise(
        1,
        [
            build_target(
                "shoulders_front", names={"en": "New front"}, parent=new_parent
            ),
            build_target("shoulders_side", parent=new_parent, order=1),
            build_target("chest", order=2),
        ],
        [("working", "completed")],
    )
    result = build_workout_session_muscle_summary(build_workout(second, first))
    assert [group.code for group in result.groups] == ["shoulders", "chest"]
    group = result.groups[0]
    assert group.names == {"en": "Old shoulders"}
    assert [region.code for region in group.regions] == [
        "shoulders_side",
        "shoulders_front",
    ]
    assert group.regions[1].names == {"en": "Old front"}


def test_summary_counts_sets_even_without_muscle_targets() -> None:
    result = build_workout_session_muscle_summary(
        build_workout(build_exercise(0, [], [("working", "completed")]))
    )
    assert result.total_working_sets == 1
    assert result.groups == []
