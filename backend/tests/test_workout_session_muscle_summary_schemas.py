from uuid import uuid4

import pytest
from app.schemas.workout_session import (
    MuscleSummaryGroupRead,
    MuscleSummaryRegionRead,
    WorkoutSessionMuscleSummaryRead,
)
from pydantic import BaseModel, ValidationError


def test_summary_serializes_groups_and_regions() -> None:
    session_id = uuid4()
    summary = WorkoutSessionMuscleSummaryRead(
        session_id=session_id,
        total_working_sets=4,
        groups=[
            MuscleSummaryGroupRead(
                code="shoulders",
                names={"en": "Shoulders"},
                primary_sets=3,
                secondary_sets=1,
                unspecified_secondary_sets=1,
                regions=[
                    MuscleSummaryRegionRead(
                        code="shoulders_front",
                        names={"en": "Front delts"},
                        primary_sets=3,
                    ),
                ],
            ),
        ],
    )

    assert summary.model_dump(mode="json") == {
        "session_id": str(session_id),
        "total_working_sets": 4,
        "groups": [
            {
                "code": "shoulders",
                "names": {"en": "Shoulders"},
                "primary_sets": 3,
                "secondary_sets": 1,
                "unspecified_primary_sets": 0,
                "unspecified_secondary_sets": 1,
                "regions": [
                    {
                        "code": "shoulders_front",
                        "names": {"en": "Front delts"},
                        "primary_sets": 3,
                        "secondary_sets": 0,
                    }
                ],
            }
        ],
    }


def test_summary_serializes_no_working_sets() -> None:
    session_id = uuid4()
    summary = WorkoutSessionMuscleSummaryRead(
        session_id=session_id, total_working_sets=0, groups=[]
    )
    assert summary.model_dump(mode="json") == {
        "session_id": str(session_id),
        "total_working_sets": 0,
        "groups": [],
    }


def test_groups_have_independent_region_lists() -> None:
    first = MuscleSummaryGroupRead(code="shoulders", names={"en": "Shoulders"})
    second = MuscleSummaryGroupRead(code="back", names={"en": "Back"})
    first.regions.append(
        MuscleSummaryRegionRead(code="shoulders_front", names={"en": "Front delts"})
    )
    assert second.regions == []


@pytest.mark.parametrize(
    ("schema", "field"),
    [
        (MuscleSummaryRegionRead, "primary_sets"),
        (MuscleSummaryRegionRead, "secondary_sets"),
        (MuscleSummaryGroupRead, "primary_sets"),
        (MuscleSummaryGroupRead, "secondary_sets"),
        (MuscleSummaryGroupRead, "unspecified_primary_sets"),
        (MuscleSummaryGroupRead, "unspecified_secondary_sets"),
    ],
)
def test_muscle_counts_must_be_nonnegative(schema: type[BaseModel], field: str) -> None:
    with pytest.raises(ValidationError) as error:
        schema.model_validate({"code": "chest", "names": {"en": "Chest"}, field: -1})
    assert error.value.errors()[0]["loc"] == (field,)


def test_total_working_sets_must_be_nonnegative() -> None:
    with pytest.raises(ValidationError) as error:
        WorkoutSessionMuscleSummaryRead(
            session_id=uuid4(), total_working_sets=-1, groups=[]
        )
    assert error.value.errors()[0]["loc"] == ("total_working_sets",)
