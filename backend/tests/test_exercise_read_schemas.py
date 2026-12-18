from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from app.db.models import Exercise, ExerciseMuscleGroup, MuscleGroup
from app.schemas.exercise import ExerciseRead, MuscleGroupRead, MuscleTargetRead
from pydantic import ValidationError


@pytest.mark.parametrize("parent_code", [None, "chest"])
def test_muscle_group_read_includes_hierarchy_and_order(
    parent_code: str | None,
) -> None:
    data = {
        "code": "chest" if parent_code is None else "chest_upper",
        "names": {"en": "Chest" if parent_code is None else "Upper chest"},
        "parent_code": parent_code,
        "sort_order": 0,
    }

    result = MuscleGroupRead.model_validate(SimpleNamespace(**data))

    assert result.model_dump() == data


def test_root_target_read_has_no_parent() -> None:
    data = {
        "code": "chest",
        "names": {"en": "Chest", "uk": "Груди"},
        "role": "primary",
        "sort_order": 0,
        "parent": None,
    }

    result = MuscleTargetRead.model_validate(SimpleNamespace(**data))

    assert result.model_dump() == data


def test_region_target_read_includes_parent_metadata() -> None:
    parent = {"code": "shoulders", "names": {"en": "Shoulders"}, "sort_order": 2}
    target = SimpleNamespace(
        code="shoulders_front",
        names={"en": "Anterior deltoid"},
        role="secondary",
        sort_order=0,
        parent=SimpleNamespace(**parent),
    )

    result = MuscleTargetRead.model_validate(target)

    assert result.model_dump() == {
        "code": "shoulders_front",
        "names": {"en": "Anterior deltoid"},
        "role": "secondary",
        "sort_order": 0,
        "parent": parent,
    }
    assert "parent_code" not in result.model_dump()["parent"]


@pytest.mark.parametrize("archived", [False, True])
def test_exercise_read_serializes_new_response_contract(archived: bool) -> None:
    now = datetime.now(UTC)
    exercise_id = uuid4()
    target = {
        "code": "chest",
        "names": {"en": "Chest"},
        "role": "primary",
        "sort_order": 0,
        "parent": None,
    }
    exercise = SimpleNamespace(
        id=exercise_id,
        code=None,
        names={"en": "My press"},
        muscle_targets=[SimpleNamespace(**target)],
        archived_at=now if archived else None,
        created_at=now,
        updated_at=now,
    )

    result = ExerciseRead.model_validate(exercise)

    assert result.model_dump() == {
        "id": exercise_id,
        "code": None,
        "names": {"en": "My press"},
        "muscle_targets": [target],
        "archived_at": now if archived else None,
        "created_at": now,
        "updated_at": now,
    }
    assert result.model_dump(mode="json")["id"] == str(exercise_id)
    assert "muscle_groups" not in result.model_dump()


@pytest.mark.parametrize("field", ["parent_code", "sort_order"])
def test_muscle_group_read_requires_hierarchy_metadata(field: str) -> None:
    data = {
        "code": "chest",
        "names": {"en": "Chest"},
        "parent_code": None,
        "sort_order": 0,
    }
    del data[field]

    with pytest.raises(ValidationError) as error:
        MuscleGroupRead.model_validate(data)

    assert any(
        item["loc"] == (field,) and item["type"] == "missing"
        for item in error.value.errors()
    )


def test_exercise_read_serializes_orm_links_in_catalog_order() -> None:
    now = datetime.now(UTC)
    chest = MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0)
    upper = MuscleGroup(
        code="chest_upper", names={"en": "Upper chest"}, sort_order=0, parent=chest
    )
    middle = MuscleGroup(
        code="chest_middle", names={"en": "Middle chest"}, sort_order=1, parent=chest
    )
    back = MuscleGroup(code="back", names={"en": "Back"}, sort_order=1)
    exercise = Exercise(
        id=uuid4(),
        names={"en": "My press"},
        created_at=now,
        updated_at=now,
        muscle_targets=[
            ExerciseMuscleGroup(muscle_group=back, role="secondary"),
            ExerciseMuscleGroup(muscle_group=middle, role="secondary"),
            ExerciseMuscleGroup(muscle_group=upper, role="primary"),
        ],
    )

    result = ExerciseRead.model_validate(exercise)

    assert [target.code for target in result.muscle_targets] == [
        "chest_upper",
        "chest_middle",
        "back",
    ]
    assert result.muscle_targets[0].model_dump() == {
        "code": "chest_upper",
        "role": "primary",
        "names": {"en": "Upper chest"},
        "sort_order": 0,
        "parent": {"code": "chest", "names": {"en": "Chest"}, "sort_order": 0},
    }
    assert result.muscle_targets[-1].parent is None


def test_muscle_group_read_rejects_negative_order() -> None:
    with pytest.raises(ValidationError):
        MuscleGroupRead.model_validate(
            {
                "code": "chest",
                "names": {"en": "Chest"},
                "parent_code": None,
                "sort_order": -1,
            }
        )
