import importlib.util
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
import sqlalchemy as sa
from sqlalchemy.engine import Connection


@pytest.fixture(scope="module")
def hierarchy_migration() -> ModuleType:
    versions = Path(__file__).resolve().parents[1] / "migrations" / "versions"
    files = list(versions.glob("*_add_muscle_group_hierarchy.py"))
    assert len(files) == 1, "Create exactly one 'add muscle group hierarchy' revision"
    path = files[0]
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_hierarchy_migration_follows_existing_seed(
    hierarchy_migration: ModuleType,
) -> None:
    assert hierarchy_migration.down_revision == "54819c34e37a"


def test_hierarchy_catalog_has_twelve_unique_roots(
    hierarchy_migration: ModuleType,
) -> None:
    codes = [code for code, _, _ in hierarchy_migration.ROOT_GROUPS]

    assert len(codes) == 12
    assert len(set(codes)) == 12


def test_hierarchy_preserves_existing_roots_and_adds_two_new_roots(
    hierarchy_migration: ModuleType,
) -> None:
    codes = {code for code, _, _ in hierarchy_migration.ROOT_GROUPS}

    assert codes == {
        "chest",
        "back",
        "shoulders",
        "biceps",
        "triceps",
        "forearms",
        "core",
        "glutes",
        "quadriceps",
        "hamstrings",
        "adductors",
        "calves",
    }


def test_hierarchy_root_labels_are_non_empty_and_trimmed(
    hierarchy_migration: ModuleType,
) -> None:
    for _, uk, en in hierarchy_migration.ROOT_GROUPS:
        assert isinstance(uk, str) and uk and uk == uk.strip()
        assert isinstance(en, str) and en and en == en.strip()


def test_hierarchy_root_codes_fit_database_column(
    hierarchy_migration: ModuleType,
) -> None:
    for code, _, _ in hierarchy_migration.ROOT_GROUPS:
        assert isinstance(code, str)
        assert 1 <= len(code) <= 40
        assert code == code.strip()


def test_hierarchy_root_order_matches_product_plan(
    hierarchy_migration: ModuleType,
) -> None:
    assert [code for code, _, _ in hierarchy_migration.ROOT_GROUPS] == [
        "chest",
        "back",
        "shoulders",
        "biceps",
        "triceps",
        "forearms",
        "core",
        "glutes",
        "quadriceps",
        "hamstrings",
        "adductors",
        "calves",
    ]


def test_hierarchy_catalog_has_thirty_eight_regions(
    hierarchy_migration: ModuleType,
) -> None:
    assert (
        sum(len(regions) for regions in hierarchy_migration.REGION_GROUPS.values())
        == 38
    )


def test_hierarchy_regions_belong_to_existing_roots(
    hierarchy_migration: ModuleType,
) -> None:
    roots = {code for code, _, _ in hierarchy_migration.ROOT_GROUPS}

    assert set(hierarchy_migration.REGION_GROUPS) == roots


def test_hierarchy_region_counts_match_product_plan(
    hierarchy_migration: ModuleType,
) -> None:
    assert {
        parent: len(regions)
        for parent, regions in hierarchy_migration.REGION_GROUPS.items()
    } == {
        "chest": 3,
        "back": 4,
        "shoulders": 3,
        "biceps": 2,
        "triceps": 3,
        "forearms": 3,
        "core": 3,
        "glutes": 3,
        "quadriceps": 4,
        "hamstrings": 3,
        "adductors": 5,
        "calves": 2,
    }


def test_hierarchy_region_codes_are_unique_and_distinct_from_roots(
    hierarchy_migration: ModuleType,
) -> None:
    roots = {code for code, _, _ in hierarchy_migration.ROOT_GROUPS}
    codes = [
        f"{parent}_{suffix}"
        for parent, regions in hierarchy_migration.REGION_GROUPS.items()
        for suffix, _, _ in regions
    ]

    assert len(set(codes)) == len(codes)
    assert set(codes).isdisjoint(roots)


def test_hierarchy_region_codes_and_labels_are_valid(
    hierarchy_migration: ModuleType,
) -> None:
    for parent, regions in hierarchy_migration.REGION_GROUPS.items():
        for suffix, uk, en in regions:
            code = f"{parent}_{suffix}"
            assert isinstance(suffix, str) and suffix and suffix == suffix.strip()
            assert 1 <= len(code) <= 40
            assert isinstance(uk, str) and uk and uk == uk.strip()
            assert isinstance(en, str) and en and en == en.strip()


def test_hierarchy_builder_returns_fifty_rows_with_roots_first(
    hierarchy_migration: ModuleType,
) -> None:
    rows = hierarchy_migration.build_muscle_group_rows()

    assert len(rows) == 50
    assert all(row["parent_code"] is None for row in rows[:12])
    assert all(row["parent_code"] is not None for row in rows[12:])
    assert [row["sort_order"] for row in rows[:12]] == list(range(12))


def test_hierarchy_builder_preserves_localized_names_and_parent(
    hierarchy_migration: ModuleType,
) -> None:
    rows = {row["code"]: row for row in hierarchy_migration.build_muscle_group_rows()}

    assert rows["chest"] == {
        "code": "chest",
        "names": {"uk": "Груди", "en": "Chest"},
        "parent_code": None,
        "sort_order": 0,
    }
    assert rows["chest_middle"] == {
        "code": "chest_middle",
        "names": {"uk": "Середина грудей", "en": "Middle chest"},
        "parent_code": "chest",
        "sort_order": 1,
    }


def test_hierarchy_builder_numbers_regions_within_each_parent(
    hierarchy_migration: ModuleType,
) -> None:
    rows = hierarchy_migration.build_muscle_group_rows()

    for parent in hierarchy_migration.REGION_GROUPS:
        positions = [row["sort_order"] for row in rows if row["parent_code"] == parent]
        assert positions == list(range(len(positions)))


def test_hierarchy_builder_rejects_duplicate_roots(
    hierarchy_migration: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    roots = hierarchy_migration.ROOT_GROUPS
    monkeypatch.setattr(hierarchy_migration, "ROOT_GROUPS", roots + (roots[0],))

    with pytest.raises(ValueError):
        hierarchy_migration.build_muscle_group_rows()


@pytest.mark.parametrize("parent", ["missing", "chest_upper"])
def test_hierarchy_builder_rejects_unknown_or_non_root_parent(
    hierarchy_migration: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    parent: str,
) -> None:
    regions = {
        **hierarchy_migration.REGION_GROUPS,
        parent: (("child", "Підгрупа", "Region"),),
    }
    monkeypatch.setattr(hierarchy_migration, "REGION_GROUPS", regions)

    with pytest.raises(ValueError):
        hierarchy_migration.build_muscle_group_rows()


def test_hierarchy_builder_rejects_duplicate_regions(
    hierarchy_migration: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    regions = {
        **hierarchy_migration.REGION_GROUPS,
        "chest": (("upper", "Верх грудей", "Upper chest"),) * 2,
    }
    monkeypatch.setattr(hierarchy_migration, "REGION_GROUPS", regions)

    with pytest.raises(ValueError):
        hierarchy_migration.build_muscle_group_rows()


def test_hierarchy_builder_rejects_root_region_code_collision(
    hierarchy_migration: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        hierarchy_migration,
        "ROOT_GROUPS",
        hierarchy_migration.ROOT_GROUPS + (("chest_upper", "Інша група", "Other"),),
    )

    with pytest.raises(ValueError):
        hierarchy_migration.build_muscle_group_rows()


@pytest.fixture
def preflight_connection() -> Iterator[Connection]:
    # Only historical columns read by the preflight; independent of current ORM.
    metadata = sa.MetaData()
    for name in (
        "users",
        "auth_sessions",
        "workout_templates",
        "workout_template_exercises",
        "workout_template_sets",
        "workout_sessions",
        "workout_session_exercises",
        "workout_session_sets",
    ):
        sa.Table(name, metadata, sa.Column("id", sa.Integer(), primary_key=True))
    sa.Table(
        "exercises",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_user_id", sa.String(), nullable=True),
    )
    engine = sa.create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            metadata.create_all(connection)
            yield connection
    finally:
        engine.dispose()


@pytest.mark.parametrize("system_count", [0, 16])
def test_hierarchy_preflight_accepts_database_without_personal_data(
    hierarchy_migration: ModuleType,
    preflight_connection: Connection,
    system_count: int,
) -> None:
    exercises = sa.Table("exercises", sa.MetaData(), autoload_with=preflight_connection)
    if system_count:
        preflight_connection.execute(
            exercises.insert(),
            [{"id": index, "owner_user_id": None} for index in range(system_count)],
        )
    before = sa.inspect(preflight_connection).get_table_names()

    hierarchy_migration.assert_no_personal_data(preflight_connection)

    assert sa.inspect(preflight_connection).get_table_names() == before
    assert (
        preflight_connection.scalar(sa.select(sa.func.count()).select_from(exercises))
        == system_count
    )


@pytest.mark.parametrize(
    "table_name",
    [
        "users",
        "auth_sessions",
        "workout_templates",
        "workout_template_exercises",
        "workout_template_sets",
        "workout_sessions",
        "workout_session_exercises",
        "workout_session_sets",
    ],
)
def test_hierarchy_preflight_rejects_personal_rows_without_deleting_them(
    hierarchy_migration: ModuleType,
    preflight_connection: Connection,
    table_name: str,
) -> None:
    table = sa.Table(table_name, sa.MetaData(), autoload_with=preflight_connection)
    preflight_connection.execute(table.insert().values(id=1))

    with pytest.raises(RuntimeError, match="personal data"):
        hierarchy_migration.assert_no_personal_data(preflight_connection)

    assert (
        preflight_connection.scalar(sa.select(sa.func.count()).select_from(table)) == 1
    )


def test_hierarchy_preflight_rejects_custom_exercise_without_deleting_it(
    hierarchy_migration: ModuleType,
    preflight_connection: Connection,
) -> None:
    exercises = sa.Table("exercises", sa.MetaData(), autoload_with=preflight_connection)
    preflight_connection.execute(
        exercises.insert().values(id=1, owner_user_id="original-owner")
    )

    with pytest.raises(RuntimeError, match="personal data"):
        hierarchy_migration.assert_no_personal_data(preflight_connection)

    assert preflight_connection.scalar(sa.select(exercises.c.owner_user_id)) == (
        "original-owner"
    )


def test_hierarchy_upgrade_rejects_personal_data_before_ddl(
    hierarchy_migration: ModuleType,
    preflight_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    users = sa.Table("users", sa.MetaData(), autoload_with=preflight_connection)
    preflight_connection.execute(users.insert().values(id=1))
    # No DDL methods: attempting schema changes before refusal must fail the test.
    monkeypatch.setattr(
        hierarchy_migration,
        "op",
        SimpleNamespace(get_bind=lambda: preflight_connection),
    )

    with pytest.raises(RuntimeError, match="personal data"):
        hierarchy_migration.upgrade()

    assert preflight_connection.scalar(sa.select(users.c.id)) == 1


def test_hierarchy_upgrade_rejects_invalid_catalog_before_ddl(
    hierarchy_migration: ModuleType,
    preflight_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        hierarchy_migration,
        "REGION_GROUPS",
        {"missing": (("region", "Підгрупа", "Region"),)},
    )
    monkeypatch.setattr(
        hierarchy_migration,
        "op",
        SimpleNamespace(get_bind=lambda: preflight_connection),
    )

    with pytest.raises(ValueError):
        hierarchy_migration.upgrade()


@pytest.mark.parametrize("change", ["missing", "extra", "empty"])
def test_hierarchy_upgrade_rejects_unexpected_old_catalog_before_ddl(
    hierarchy_migration: ModuleType,
    preflight_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
    change: str,
) -> None:
    groups = sa.Table(
        "muscle_groups",
        sa.MetaData(),
        sa.Column("code", sa.String(40), primary_key=True),
        sa.Column("names", sa.JSON(), nullable=False),
    )
    groups.create(preflight_connection)
    codes = [
        "chest",
        "back",
        "shoulders",
        "biceps",
        "triceps",
        "core",
        "glutes",
        "quadriceps",
        "hamstrings",
        "calves",
    ]
    if change == "missing":
        codes.remove("chest")
    elif change == "extra":
        codes.append("unexpected")
    else:
        codes = []
    if codes:
        preflight_connection.execute(
            groups.insert(), [{"code": code, "names": {"en": code}} for code in codes]
        )
    monkeypatch.setattr(
        hierarchy_migration,
        "op",
        SimpleNamespace(get_bind=lambda: preflight_connection),
    )

    with pytest.raises(RuntimeError, match="original ten muscle groups"):
        hierarchy_migration.upgrade()

    assert set(preflight_connection.scalars(sa.select(groups.c.code))) == set(codes)
    assert {
        column["name"]
        for column in sa.inspect(preflight_connection).get_columns("muscle_groups")
    } == {"code", "names"}


@pytest.fixture
def hierarchy_seed_connection(
    preflight_connection: Connection,
    hierarchy_migration: ModuleType,
) -> Connection:
    # Minimal SQL schema for testing the read-only downgrade preconditions.
    metadata = sa.MetaData()
    groups = sa.Table(
        "muscle_groups",
        metadata,
        sa.Column("code", sa.String(40), primary_key=True),
        sa.Column("names", sa.JSON(), nullable=False),
        sa.Column("parent_code", sa.String(40), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False),
    )
    sa.Table(
        "exercise_muscle_groups",
        metadata,
        sa.Column("exercise_id", sa.Integer(), primary_key=True),
        sa.Column("muscle_group_code", sa.String(40), primary_key=True),
    )
    metadata.create_all(preflight_connection)
    preflight_connection.execute(
        groups.insert(), hierarchy_migration.build_muscle_group_rows()
    )
    exercises = sa.Table("exercises", sa.MetaData(), autoload_with=preflight_connection)
    preflight_connection.execute(exercises.insert().values(id=1, owner_user_id=None))
    return preflight_connection


def test_hierarchy_downgrade_preflight_accepts_clean_seed(
    hierarchy_migration: ModuleType,
    hierarchy_seed_connection: Connection,
) -> None:
    hierarchy_migration.assert_hierarchy_can_downgrade(hierarchy_seed_connection)

    groups = sa.Table(
        "muscle_groups", sa.MetaData(), autoload_with=hierarchy_seed_connection
    )
    assert (
        hierarchy_seed_connection.scalar(sa.select(sa.func.count()).select_from(groups))
        == 50
    )


def test_hierarchy_downgrade_preflight_accepts_links_to_old_roots(
    hierarchy_migration: ModuleType,
    hierarchy_seed_connection: Connection,
) -> None:
    links = sa.Table(
        "exercise_muscle_groups", sa.MetaData(), autoload_with=hierarchy_seed_connection
    )
    hierarchy_seed_connection.execute(
        links.insert().values(exercise_id=1, muscle_group_code="chest")
    )

    hierarchy_migration.assert_hierarchy_can_downgrade(hierarchy_seed_connection)

    assert hierarchy_seed_connection.scalar(sa.select(links.c.muscle_group_code)) == (
        "chest"
    )


def test_hierarchy_downgrade_preflight_rejects_personal_data(
    hierarchy_migration: ModuleType,
    hierarchy_seed_connection: Connection,
) -> None:
    users = sa.Table("users", sa.MetaData(), autoload_with=hierarchy_seed_connection)
    hierarchy_seed_connection.execute(users.insert().values(id=1))

    with pytest.raises(RuntimeError, match="personal data"):
        hierarchy_migration.assert_hierarchy_can_downgrade(hierarchy_seed_connection)

    assert hierarchy_seed_connection.scalar(sa.select(users.c.id)) == 1


@pytest.mark.parametrize("code", ["forearms", "adductors", "chest_upper"])
def test_hierarchy_downgrade_preflight_rejects_links_to_removed_groups(
    hierarchy_migration: ModuleType,
    hierarchy_seed_connection: Connection,
    code: str,
) -> None:
    links = sa.Table(
        "exercise_muscle_groups", sa.MetaData(), autoload_with=hierarchy_seed_connection
    )
    hierarchy_seed_connection.execute(
        links.insert().values(exercise_id=1, muscle_group_code=code)
    )

    with pytest.raises(RuntimeError, match="exercise links"):
        hierarchy_migration.assert_hierarchy_can_downgrade(hierarchy_seed_connection)

    assert (
        hierarchy_seed_connection.scalar(sa.select(links.c.muscle_group_code)) == code
    )


@pytest.mark.parametrize("change", ["names", "parent", "order", "missing", "extra"])
def test_hierarchy_downgrade_preflight_rejects_changed_catalog_without_writes(
    hierarchy_migration: ModuleType,
    hierarchy_seed_connection: Connection,
    change: str,
) -> None:
    groups = sa.Table(
        "muscle_groups", sa.MetaData(), autoload_with=hierarchy_seed_connection
    )
    if change == "names":
        statement = (
            groups.update()
            .where(groups.c.code == "chest")
            .values(names={"en": "Edited"})
        )
    elif change == "parent":
        statement = (
            groups.update()
            .where(groups.c.code == "chest_upper")
            .values(parent_code="back")
        )
    elif change == "order":
        statement = (
            groups.update().where(groups.c.code == "chest").values(sort_order=99)
        )
    elif change == "missing":
        statement = groups.delete().where(groups.c.code == "chest_upper")
    else:
        statement = groups.insert().values(
            code="extra", names={"en": "Extra"}, parent_code=None, sort_order=12
        )
    hierarchy_seed_connection.execute(statement)
    before = list(hierarchy_seed_connection.execute(sa.select(groups)).mappings())

    with pytest.raises(RuntimeError, match="unchanged muscle group seed"):
        hierarchy_migration.assert_hierarchy_can_downgrade(hierarchy_seed_connection)

    assert (
        list(hierarchy_seed_connection.execute(sa.select(groups)).mappings()) == before
    )


@pytest.mark.parametrize(
    ("blocker", "message"),
    [
        ("personal", "personal data"),
        ("catalog", "unchanged muscle group seed"),
        ("link", "exercise links"),
    ],
)
def test_hierarchy_downgrade_refuses_before_deleting_data_or_changing_schema(
    hierarchy_migration: ModuleType,
    hierarchy_seed_connection: Connection,
    monkeypatch: pytest.MonkeyPatch,
    blocker: str,
    message: str,
) -> None:
    metadata = sa.MetaData()
    metadata.reflect(hierarchy_seed_connection)
    groups = metadata.tables["muscle_groups"]
    if blocker == "personal":
        statement = metadata.tables["users"].insert().values(id=1)
    elif blocker == "catalog":
        statement = (
            groups.update()
            .where(groups.c.code == "chest")
            .values(names={"en": "Changed"})
        )
    else:
        statement = (
            metadata.tables["exercise_muscle_groups"]
            .insert()
            .values(exercise_id=1, muscle_group_code="chest_upper")
        )
    hierarchy_seed_connection.execute(statement)
    before = {
        name: list(hierarchy_seed_connection.execute(sa.select(table)).mappings())
        for name, table in metadata.tables.items()
    }
    monkeypatch.setattr(
        hierarchy_migration,
        "op",
        SimpleNamespace(get_bind=lambda: hierarchy_seed_connection),
    )

    with pytest.raises(RuntimeError, match=message):
        hierarchy_migration.downgrade()

    for name, table in metadata.tables.items():
        assert (
            list(hierarchy_seed_connection.execute(sa.select(table)).mappings())
            == before[name]
        )
