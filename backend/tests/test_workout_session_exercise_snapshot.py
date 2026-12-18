from app.db.models import Exercise, ExerciseMuscleGroup, MuscleGroup
from app.services import workout_session as workout_session_service


def test_exercise_snapshot_copies_muscle_roles_and_parent_metadata() -> None:
    chest = MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0)
    upper = MuscleGroup(
        code="chest_upper", names={"en": "Upper chest"}, sort_order=0, parent=chest
    )
    triceps = MuscleGroup(code="triceps", names={"en": "Triceps"}, sort_order=4)
    primary = ExerciseMuscleGroup(muscle_group=upper, role="primary")
    exercise = Exercise(
        names={"en": "Incline press"},
        muscle_targets=[
            ExerciseMuscleGroup(muscle_group=triceps, role="secondary"),
            primary,
        ],
    )

    snapshot = workout_session_service.build_exercise_snapshot(exercise)
    exercise.names["en"] = "Renamed press"
    chest.names["en"] = "Renamed parent"
    upper.names["en"] = "Renamed subgroup"
    primary.role = "secondary"

    assert snapshot == {
        "names": {"en": "Incline press"},
        "muscle_targets": [
            {
                "code": "chest_upper",
                "names": {"en": "Upper chest"},
                "role": "primary",
                "sort_order": 0,
                "parent": {"code": "chest", "names": {"en": "Chest"}, "sort_order": 0},
            },
            {
                "code": "triceps",
                "names": {"en": "Triceps"},
                "role": "secondary",
                "sort_order": 4,
                "parent": None,
            },
        ],
    }
