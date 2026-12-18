import pytest
from app.schemas.exercise import ExerciseUpdate
from pydantic import ValidationError


def test_exercise_update_accepts_name_and_locale_without_targets() -> None:
    update = ExerciseUpdate.model_validate(
        {"name": "  Жим на похилій лаві  ", "locale": "uk"}
    )

    assert update.model_dump(exclude_unset=True) == {
        "name": "Жим на похилій лаві",
        "locale": "uk",
    }


def test_exercise_update_accepts_only_targets() -> None:
    targets = [
        {"code": "shoulders_front", "role": "primary"},
        {"code": "shoulders_side", "role": "primary"},
        {"code": "triceps", "role": "secondary"},
    ]

    update = ExerciseUpdate.model_validate({"muscle_targets": targets})

    assert update.model_dump(exclude_unset=True) == {"muscle_targets": targets}


def test_exercise_update_accepts_all_fields() -> None:
    data = {
        "name": "Bench press",
        "locale": "en",
        "muscle_targets": [{"code": "chest", "role": "primary"}],
    }

    update = ExerciseUpdate.model_validate(data)

    assert update.model_dump(exclude_unset=True) == data


def test_exercise_update_validates_name_length_after_trimming() -> None:
    update = ExerciseUpdate.model_validate(
        {"name": "  " + "x" * 120 + "  ", "locale": "en"}
    )

    assert update.name == "x" * 120


@pytest.mark.parametrize(
    "data",
    [
        {},
        {"name": "Bench press"},
        {"locale": "en"},
        {"name": None, "locale": "en"},
        {"name": "Bench press", "locale": None},
        {"name": None, "locale": None},
        {"muscle_targets": None},
        {"name": "Bench press", "locale": "en", "muscle_targets": None},
        {"name": "   ", "locale": "en"},
        {"name": "x" * 121, "locale": "en"},
        {"name": 123, "locale": "en"},
        {"name": "Bench press", "locale": "de"},
        {"muscle_targets": []},
        {"muscle_targets": [{"code": "chest", "role": "secondary"}]},
        {"muscle_targets": [{"code": "chest", "role": "invalid"}]},
        {
            "muscle_targets": [
                {"code": "chest", "role": "primary"},
                {"code": "chest", "role": "secondary"},
            ]
        },
        {
            "muscle_targets": [
                {"code": "chest", "role": "primary"},
                {"code": "chest", "role": "primary"},
            ]
        },
        {
            "muscle_targets": [
                {"code": f"group_{index}", "role": "primary"} for index in range(51)
            ]
        },
    ],
)
def test_exercise_update_rejects_invalid_data(data: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ExerciseUpdate.model_validate(data)


@pytest.mark.parametrize("count", [11, 50])
def test_exercise_update_accepts_targets_above_old_limit(count: int) -> None:
    update = ExerciseUpdate.model_validate(
        {
            "muscle_targets": [
                {"code": f"group_{index}", "role": "primary"} for index in range(count)
            ]
        }
    )

    assert update.muscle_targets is not None
    assert len(update.muscle_targets) == count


@pytest.mark.parametrize(
    "field", ["owner_user_id", "code", "archived_at", "muscle_group_codes"]
)
def test_exercise_update_rejects_extra_fields(field: str) -> None:
    data = {"name": "Bench press", "locale": "en", field: "unexpected"}

    with pytest.raises(ValidationError) as error:
        ExerciseUpdate.model_validate(data)

    assert any(
        item["loc"] == (field,) and item["type"] == "extra_forbidden"
        for item in error.value.errors()
    )


@pytest.mark.parametrize("data", [None, [], "Bench press", 123])
def test_exercise_update_rejects_non_object_payload(data: object) -> None:
    with pytest.raises(ValidationError):
        ExerciseUpdate.model_validate(data)
