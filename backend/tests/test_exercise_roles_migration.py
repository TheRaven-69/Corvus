import importlib.util
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.engine import Connection


def load_migration(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def roles_migration() -> ModuleType:
    versions = Path(__file__).resolve().parents[1] / "migrations" / "versions"
    files = list(versions.glob("*_add_exercise_roles_and_archive.py"))
    assert len(files) == 1, (
        "Create exactly one 'add exercise roles and archive' revision"
    )
    return load_migration(files[0])


@pytest.fixture(scope="module")
def original_exercise_seed() -> ModuleType:
    path = (
        Path(__file__).resolve().parents[1]
        / "migrations"
        / "versions"
        / "54819c34e37a_seed_basic_system_exercises.py"
    )
    return load_migration(path)


def test_roles_migration_follows_hierarchy(roles_migration: ModuleType) -> None:
    assert roles_migration.down_revision == "5e25f56f8a79"


def test_roles_migration_preserves_all_sixteen_system_exercise_codes(
    roles_migration: ModuleType, original_exercise_seed: ModuleType
) -> None:
    assert len(roles_migration.LEGACY_TARGETS) == 16
    assert set(roles_migration.LEGACY_TARGETS) == {
        code for code, _, _, _ in original_exercise_seed.BASIC_EXERCISES
    }


def test_roles_migration_records_original_links_for_lossless_downgrade(
    roles_migration: ModuleType, original_exercise_seed: ModuleType
) -> None:
    assert roles_migration.LEGACY_TARGETS == {
        code: groups for code, _, _, groups in original_exercise_seed.BASIC_EXERCISES
    }


def test_roles_migration_preserves_deterministic_exercise_ids(
    roles_migration: ModuleType, original_exercise_seed: ModuleType
) -> None:
    expected = {
        code: original_exercise_seed.exercise_id_for(code)
        for code, _, _, _ in original_exercise_seed.BASIC_EXERCISES
    }
    actual = {
        code: roles_migration.exercise_id_for(code)
        for code in roles_migration.LEGACY_TARGETS
    }

    assert actual == expected
    assert len(set(actual.values())) == 16


def test_updated_targets_cover_the_original_system_exercises(
    roles_migration: ModuleType, original_exercise_seed: ModuleType
) -> None:
    assert set(roles_migration.UPDATED_TARGETS) == {
        code for code, _, _, _ in original_exercise_seed.BASIC_EXERCISES
    }


def test_updated_targets_use_valid_distinct_groups_with_at_least_one_primary(
    roles_migration: ModuleType,
) -> None:
    versions = Path(roles_migration.__file__).resolve().parent
    hierarchy = load_migration(versions / "5e25f56f8a79_add_muscle_group_hierarchy.py")
    parents = {
        row["code"]: row["parent_code"] for row in hierarchy.build_muscle_group_rows()
    }

    for exercise_code, (primary, secondary) in roles_migration.UPDATED_TARGETS.items():
        codes = (*primary, *secondary)
        unique_codes = set(codes)
        assert primary, exercise_code
        assert len(unique_codes) == len(codes), exercise_code
        assert unique_codes <= parents.keys(), exercise_code
        assert all(parents[code] not in unique_codes for code in codes), exercise_code


@pytest.fixture
def legacy_seed_connection(original_exercise_seed: ModuleType) -> Iterator[Connection]:
    metadata = sa.MetaData()
    sa.Table(
        "exercises",
        metadata,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_user_id", sa.Uuid()),
        sa.Column("code", sa.String(80), unique=True),
        sa.Column("names", sa.JSON(), nullable=False),
    )
    sa.Table(
        "exercise_muscle_groups",
        metadata,
        sa.Column("exercise_id", sa.Uuid(), primary_key=True),
        sa.Column("muscle_group_code", sa.String(40), primary_key=True),
    )
    engine = sa.create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            metadata.create_all(connection)
            with Operations.context(MigrationContext.configure(connection)):
                original_exercise_seed.upgrade()
            yield connection
    finally:
        engine.dispose()


def test_legacy_exercise_seed_accepts_original_rows(
    roles_migration: ModuleType, legacy_seed_connection: Connection
) -> None:
    roles_migration.assert_legacy_exercise_seed(legacy_seed_connection)


@pytest.mark.parametrize("change", ["system", "custom", "wrong_id"])
def test_legacy_exercise_seed_rejects_unexpected_exercises(
    roles_migration: ModuleType,
    legacy_seed_connection: Connection,
    original_exercise_seed: ModuleType,
    change: str,
) -> None:
    exercises = original_exercise_seed.exercises_table
    if change == "wrong_id":
        statement = (
            exercises.update().where(exercises.c.code == "crunch").values(id=uuid4())
        )
    else:
        statement = exercises.insert().values(
            id=uuid4(),
            code="unexpected" if change == "system" else None,
            owner_user_id=uuid4() if change == "custom" else None,
            names={"en": "Unexpected exercise"},
        )
    legacy_seed_connection.execute(statement)

    with pytest.raises(RuntimeError, match="original system exercise seed"):
        roles_migration.assert_legacy_exercise_seed(legacy_seed_connection)


@pytest.mark.parametrize("change", ["add", "remove"])
def test_legacy_exercise_seed_rejects_changed_links_without_rewriting_them(
    roles_migration: ModuleType,
    legacy_seed_connection: Connection,
    original_exercise_seed: ModuleType,
    change: str,
) -> None:
    links = original_exercise_seed.exercise_muscle_groups_table
    exercise_id = original_exercise_seed.exercise_id_for("crunch")
    if change == "add":
        statement = links.insert().values(
            exercise_id=exercise_id, muscle_group_code="back"
        )
    else:
        statement = links.delete().where(links.c.exercise_id == exercise_id)
    legacy_seed_connection.execute(statement)
    before = set(legacy_seed_connection.execute(sa.select(links)).tuples())

    with pytest.raises(RuntimeError, match="original exercise muscle links"):
        roles_migration.assert_legacy_exercise_seed(legacy_seed_connection)

    assert set(legacy_seed_connection.execute(sa.select(links)).tuples()) == before
