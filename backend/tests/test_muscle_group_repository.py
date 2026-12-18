import pytest
import pytest_asyncio
from app.db.models import MuscleGroup
from app.repositories import exercise as exercise_repository
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = pytest.mark.usefixtures("muscle_catalog")


@pytest_asyncio.fixture
async def muscle_catalog(db_session: AsyncSession) -> None:
    chest = MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0)
    back = MuscleGroup(code="back", names={"en": "Back"}, sort_order=1)
    upper = MuscleGroup(
        code="chest_upper", names={"en": "Upper chest"}, parent=chest, sort_order=0
    )
    middle = MuscleGroup(
        code="chest_middle", names={"en": "Middle chest"}, parent=chest, sort_order=0
    )
    db_session.add_all([back, upper, middle])
    await db_session.commit()
    db_session.expunge_all()


@pytest.mark.asyncio
async def test_list_muscle_groups_orders_by_position_then_code(
    db_session: AsyncSession,
) -> None:
    groups = await exercise_repository.list_muscle_groups(db_session)

    assert [group.code for group in groups] == [
        "chest",
        "chest_middle",
        "chest_upper",
        "back",
    ]


@pytest.mark.asyncio
async def test_list_muscle_groups_loads_parent_metadata_without_lazy_queries(
    db_session: AsyncSession,
) -> None:
    groups = await exercise_repository.list_muscle_groups(db_session)
    db_session.expunge_all()
    by_code = {group.code: group for group in groups}

    assert by_code["chest"].parent is None
    region = by_code["chest_upper"]
    assert region.parent_code == "chest"
    assert region.parent is not None
    assert region.parent.names == {"en": "Chest"}
    assert region.parent.sort_order == 0


@pytest.mark.asyncio
async def test_get_muscle_groups_filters_orders_and_loads_parent(
    db_session: AsyncSession,
) -> None:
    groups = await exercise_repository.get_muscle_groups_by_codes(
        db_session, ["back", "chest_upper", "missing"]
    )
    db_session.expunge_all()

    assert [group.code for group in groups] == ["chest_upper", "back"]
    assert groups[0].parent is not None
    assert groups[0].parent.code == "chest"
    assert groups[1].parent is None


@pytest.mark.asyncio
@pytest.mark.parametrize("codes", [[], ["missing"]])
async def test_get_muscle_groups_returns_empty_for_empty_or_unknown_codes(
    db_session: AsyncSession, codes: list[str]
) -> None:
    assert await exercise_repository.get_muscle_groups_by_codes(db_session, codes) == []
