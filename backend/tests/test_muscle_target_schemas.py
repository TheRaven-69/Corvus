import pytest
from app.schemas.exercise import MuscleTargetInput
from pydantic import ValidationError


@pytest.mark.parametrize("code", ["chest", "chest_upper"])
@pytest.mark.parametrize("role", ["primary", "secondary"])
def test_muscle_target_accepts_valid_data(code: str, role: str) -> None:
    target = MuscleTargetInput.model_validate({"code": code, "role": role})

    assert target.model_dump() == {"code": code, "role": role}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("code", ""),
        ("code", "x" * 41),
        ("code", None),
        ("code", 123),
        ("role", "tertiary"),
        ("role", "PRIMARY"),
        ("role", ""),
        ("role", None),
    ],
)
def test_muscle_target_rejects_invalid_data(field: str, value: object) -> None:
    data = {"code": "chest", "role": "primary"}
    data[field] = value

    with pytest.raises(ValidationError):
        MuscleTargetInput.model_validate(data)


@pytest.mark.parametrize("field", ["code", "role"])
def test_muscle_target_requires_both_fields(field: str) -> None:
    data = {"code": "chest", "role": "primary"}
    del data[field]

    with pytest.raises(ValidationError):
        MuscleTargetInput.model_validate(data)


def test_muscle_target_rejects_extra_fields() -> None:
    with pytest.raises(ValidationError):
        MuscleTargetInput.model_validate(
            {"code": "chest", "role": "primary", "names": {"en": "Chest"}}
        )
