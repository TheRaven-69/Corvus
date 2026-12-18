import pytest
from app.schemas.exercise import ExerciseCopy
from pydantic import ValidationError


def test_exercise_copy_accepts_empty_object() -> None:
    data = ExerciseCopy.model_validate({})

    assert data.model_dump(exclude_unset=True) == {}


def test_exercise_copy_can_be_constructed_without_overrides() -> None:
    data = ExerciseCopy()

    assert data.model_dump(exclude_unset=True) == {}


@pytest.mark.parametrize("locale", ["en", "uk"])
def test_exercise_copy_accepts_name_and_locale(locale: str) -> None:
    data = ExerciseCopy.model_validate({"name": "  My press  ", "locale": locale})

    assert data.model_dump(exclude_unset=True) == {
        "name": "My press",
        "locale": locale,
    }


def test_exercise_copy_accepts_only_target_overrides() -> None:
    targets = [
        {"code": "chest_upper", "role": "primary"},
        {"code": "triceps", "role": "secondary"},
    ]

    data = ExerciseCopy.model_validate({"muscle_targets": targets})

    assert data.model_dump(exclude_unset=True) == {"muscle_targets": targets}


def test_exercise_copy_accepts_all_overrides() -> None:
    overrides = {
        "name": "My press",
        "locale": "en",
        "muscle_targets": [{"code": "chest", "role": "primary"}],
    }

    data = ExerciseCopy.model_validate(overrides)

    assert data.model_dump(exclude_unset=True) == overrides


@pytest.mark.parametrize("field", ["name", "locale", "muscle_targets"])
def test_exercise_copy_rejects_explicit_null(field: str) -> None:
    overrides = {
        "name": "My press",
        "locale": "en",
        "muscle_targets": [{"code": "chest", "role": "primary"}],
    }
    overrides[field] = None

    with pytest.raises(ValidationError):
        ExerciseCopy.model_validate(overrides)


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": "My press"},
        {"locale": "en"},
        {"name": "   ", "locale": "en"},
        {"name": "x" * 121, "locale": "en"},
        {"name": 123, "locale": "en"},
        {"name": "My press", "locale": "de"},
        {"muscle_targets": []},
        {"muscle_targets": [{"code": "chest", "role": "secondary"}]},
        {"muscle_targets": [{"code": "chest", "role": "invalid"}]},
        {
            "muscle_targets": [
                {"code": "chest", "role": "primary"},
                {"code": "chest", "role": "secondary"},
            ]
        },
    ],
)
def test_exercise_copy_rejects_invalid_overrides(
    overrides: dict[str, object],
) -> None:
    with pytest.raises(ValidationError):
        ExerciseCopy.model_validate(overrides)


@pytest.mark.parametrize(
    "field", ["owner_user_id", "code", "archived_at", "muscle_group_codes"]
)
def test_exercise_copy_rejects_extra_fields(field: str) -> None:
    with pytest.raises(ValidationError) as error:
        ExerciseCopy.model_validate({field: "unexpected"})

    assert any(
        item["loc"] == (field,) and item["type"] == "extra_forbidden"
        for item in error.value.errors()
    )


@pytest.mark.parametrize("payload", [None, [], "copy", 123])
def test_exercise_copy_rejects_non_object_payload(payload: object) -> None:
    with pytest.raises(ValidationError):
        ExerciseCopy.model_validate(payload)
