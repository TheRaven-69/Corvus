import pytest
from app.schemas.exercise import ExerciseCreate
from pydantic import ValidationError


def test_exercise_create_accepts_and_normalizes_valid_data() -> None:
    exercise = ExerciseCreate(
        name="  Жим гантелей  ",
        locale="uk",
        muscle_targets=[
            {"code": "chest_upper", "role": "primary"},
            {"code": "triceps", "role": "secondary"},
        ],
    )

    assert exercise.name == "Жим гантелей"
    assert exercise.locale == "uk"
    assert [target.model_dump() for target in exercise.muscle_targets] == [
        {"code": "chest_upper", "role": "primary"},
        {"code": "triceps", "role": "secondary"},
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", "   "),
        ("name", "x" * 121),
        ("name", None),
        ("name", 123),
        ("locale", "de"),
        ("locale", None),
        ("muscle_targets", []),
        ("muscle_targets", None),
        ("muscle_targets", [{"code": "chest", "role": "secondary"}]),
        ("muscle_targets", [{"code": "chest", "role": "invalid"}]),
        (
            "muscle_targets",
            [
                {"code": "chest", "role": "primary"},
                {"code": "chest", "role": "primary"},
            ],
        ),
        (
            "muscle_targets",
            [
                {"code": "chest", "role": "primary"},
                {"code": "chest", "role": "secondary"},
            ],
        ),
    ],
)
def test_exercise_create_rejects_invalid_data(
    field: str,
    value: object,
) -> None:
    data = {
        "name": "Жим гантелей",
        "locale": "uk",
        "muscle_targets": [{"code": "chest", "role": "primary"}],
    }
    data[field] = value

    with pytest.raises(ValidationError):
        ExerciseCreate.model_validate(data)


def test_exercise_create_validates_name_length_after_trimming() -> None:
    exercise = ExerciseCreate(
        name="  " + "x" * 120 + "  ",
        locale="en",
        muscle_targets=[{"code": "chest", "role": "primary"}],
    )

    assert exercise.name == "x" * 120


def test_exercise_create_accepts_multiple_primary_targets() -> None:
    exercise = ExerciseCreate(
        name="Shoulder press",
        locale="en",
        muscle_targets=[
            {"code": "shoulders_front", "role": "primary"},
            {"code": "shoulders_side", "role": "primary"},
        ],
    )

    assert len(exercise.muscle_targets) == 2


@pytest.mark.parametrize("count", [11, 50])
def test_exercise_create_accepts_targets_above_old_limit(count: int) -> None:
    # Catalog membership is checked by the service, not the request schema.
    exercise = ExerciseCreate(
        name="Exercise",
        locale="en",
        muscle_targets=[
            {"code": f"group_{index}", "role": "primary"} for index in range(count)
        ],
    )

    assert len(exercise.muscle_targets) == count


def test_exercise_create_rejects_more_than_fifty_targets() -> None:
    with pytest.raises(ValidationError):
        ExerciseCreate(
            name="Exercise",
            locale="en",
            muscle_targets=[
                {"code": f"group_{index}", "role": "primary"} for index in range(51)
            ],
        )


@pytest.mark.parametrize(
    "field", ["owner_user_id", "code", "archived_at", "muscle_group_codes"]
)
def test_exercise_create_rejects_extra_fields(field: str) -> None:
    data = {
        "name": "Exercise",
        "locale": "en",
        "muscle_targets": [{"code": "chest", "role": "primary"}],
        field: "unexpected",
    }

    with pytest.raises(ValidationError):
        ExerciseCreate.model_validate(data)


def test_exercise_create_rejects_legacy_payload() -> None:
    with pytest.raises(ValidationError):
        ExerciseCreate(name="Exercise", locale="en", muscle_group_codes=["chest"])


@pytest.mark.parametrize("field", ["name", "locale", "muscle_targets"])
def test_exercise_create_requires_all_fields(field: str) -> None:
    data = {
        "name": "Exercise",
        "locale": "en",
        "muscle_targets": [{"code": "chest", "role": "primary"}],
    }
    del data[field]

    with pytest.raises(ValidationError):
        ExerciseCreate.model_validate(data)
