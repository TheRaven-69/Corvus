import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import Script, ScriptDirectory
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import IntegrityError

pytestmark = pytest.mark.integration
BACKEND_DIR = Path(__file__).resolve().parents[1]
OLD_REVISION = "54819c34e37a"
HIERARCHY_REVISION = "5e25f56f8a79"
ROLES_REVISION = "db1bc1eed9ac"


@pytest.fixture(scope="module")
def migration_scripts() -> ScriptDirectory:
    return ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini")))


@pytest.fixture(scope="module")
def hierarchy_revision(migration_scripts: ScriptDirectory) -> Script:
    revision = migration_scripts.get_revision(HIERARCHY_REVISION)
    assert revision is not None
    return revision


@pytest.fixture
def old_database(
    postgres_engine: Engine,
    migration_scripts: ScriptDirectory,
) -> Iterator[Connection]:
    # Recreate historical migrations, never the current ORM metadata.
    with postgres_engine.connect() as connection:
        transaction = connection.begin()
        try:
            context = MigrationContext.configure(connection)
            with Operations.context(context):
                revisions = list(
                    migration_scripts.iterate_revisions(OLD_REVISION, "base")
                )
                for revision in reversed(revisions):
                    revision.module.upgrade()
            yield connection
        finally:
            transaction.rollback()


def upgrade_hierarchy(connection: Connection, revision: Script) -> None:
    with Operations.context(MigrationContext.configure(connection)):
        revision.module.upgrade()


def downgrade_hierarchy(connection: Connection, revision: Script) -> None:
    with Operations.context(MigrationContext.configure(connection)):
        revision.module.downgrade()


def insert_user(connection: Connection) -> None:
    users = sa.Table("users", sa.MetaData(), autoload_with=connection)
    connection.execute(
        users.insert().values(
            id=uuid4(),
            email="migration-test@example.com",
            username="migration_test",
            first_name="Migration",
            last_name="Test",
            password_hash="not-a-real-password-hash",
        )
    )


def database_rows(connection: Connection, name: str) -> list[dict[str, object]]:
    table = sa.Table(name, sa.MetaData(), autoload_with=connection)
    result = connection.execute(sa.select(table).order_by(*table.primary_key.columns))
    return [dict(row) for row in result.mappings()]


def run_alembic(url: sa.URL, *arguments: str) -> None:
    environment = os.environ.copy()
    environment["CORVUS_DATABASE_URL"] = url.render_as_string(hide_password=False)
    environment["CORVUS_JWT_SECRET_KEY"] = (
        "migration-test-only-secret-key-with-at-least-32-bytes"
    )
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *arguments],
        cwd=BACKEND_DIR,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_alembic_full_upgrade_downgrade_and_repeat_upgrade(
    postgres_engine: Engine,
) -> None:
    # A separate database in the test-owned container isolates CLI commits.
    with postgres_engine.connect().execution_options(
        isolation_level="AUTOCOMMIT"
    ) as conn:
        conn.execute(sa.text("CREATE DATABASE corvus_cli_migration_test"))
    url = postgres_engine.url.set(database="corvus_cli_migration_test")
    engine = sa.create_engine(url)
    try:
        run_alembic(url, "upgrade", OLD_REVISION)
        with engine.connect() as connection:
            original_groups = database_rows(connection, "muscle_groups")
            original_exercises = database_rows(connection, "exercises")
            original_links = database_rows(connection, "exercise_muscle_groups")
        assert len(original_groups) == 10
        assert len(original_exercises) == 16

        run_alembic(url, "upgrade", HIERARCHY_REVISION)
        with engine.connect() as connection:
            first_catalog = database_rows(connection, "muscle_groups")
            assert len(first_catalog) == 50
            assert sum(row["parent_code"] is None for row in first_catalog) == 12
            assert database_rows(connection, "exercises") == original_exercises
            assert database_rows(connection, "exercise_muscle_groups") == original_links
            assert connection.scalar(
                sa.text("SELECT version_num FROM alembic_version")
            ) == (HIERARCHY_REVISION)

        run_alembic(url, "downgrade", OLD_REVISION)
        with engine.connect() as connection:
            assert database_rows(connection, "muscle_groups") == original_groups
            assert database_rows(connection, "exercises") == original_exercises
            assert database_rows(connection, "exercise_muscle_groups") == original_links
            assert {
                column["name"]
                for column in sa.inspect(connection).get_columns("muscle_groups")
            } == {"code", "names"}

        run_alembic(url, "upgrade", HIERARCHY_REVISION)
        with engine.connect() as connection:
            assert database_rows(connection, "muscle_groups") == first_catalog

        run_alembic(url, "upgrade", "head")
        with engine.connect() as connection:
            role_links = database_rows(connection, "exercise_muscle_groups")
            assert role_links and {row["role"] for row in role_links} == {
                "primary",
                "secondary",
            }
            assert database_rows(connection, "exercises") == [
                {**row, "archived_at": None} for row in original_exercises
            ]
            assert (
                connection.scalar(sa.text("SELECT version_num FROM alembic_version"))
                == ROLES_REVISION
            )

        run_alembic(url, "downgrade", OLD_REVISION)
        with engine.connect() as connection:
            assert database_rows(connection, "muscle_groups") == original_groups
            assert database_rows(connection, "exercise_muscle_groups") == original_links
            assert database_rows(connection, "exercises") == original_exercises

        run_alembic(url, "upgrade", "head")
        with engine.connect() as connection:
            assert database_rows(connection, "exercise_muscle_groups") == role_links
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("parent_code", "sort_order"),
    [("missing", 0), ("test_region", 0), (None, -1), (None, None)],
)
def test_postgres_enforces_parent_and_order_constraints(
    old_database: Connection,
    hierarchy_revision: Script,
    parent_code: str | None,
    sort_order: int | None,
) -> None:
    upgrade_hierarchy(old_database, hierarchy_revision)
    groups = sa.Table("muscle_groups", sa.MetaData(), autoload_with=old_database)

    with pytest.raises(IntegrityError), old_database.begin_nested():
        old_database.execute(
            groups.insert().values(
                code="test_region",
                names={"en": "Test region"},
                parent_code=parent_code,
                sort_order=sort_order,
            )
        )


def test_postgres_restricts_deleting_parent_with_regions(
    old_database: Connection,
    hierarchy_revision: Script,
) -> None:
    upgrade_hierarchy(old_database, hierarchy_revision)
    groups = sa.Table("muscle_groups", sa.MetaData(), autoload_with=old_database)

    with pytest.raises(IntegrityError), old_database.begin_nested():
        old_database.execute(groups.delete().where(groups.c.code == "forearms"))


def test_postgres_upgrade_refuses_old_users_before_schema_changes(
    old_database: Connection,
    hierarchy_revision: Script,
) -> None:
    insert_user(old_database)

    with pytest.raises(RuntimeError, match="personal data"):
        upgrade_hierarchy(old_database, hierarchy_revision)

    assert {
        column["name"]
        for column in sa.inspect(old_database).get_columns("muscle_groups")
    } == {"code", "names"}
    assert len(database_rows(old_database, "users")) == 1


def test_postgres_downgrade_refuses_new_exercise_links_without_data_loss(
    old_database: Connection,
    hierarchy_revision: Script,
) -> None:
    upgrade_hierarchy(old_database, hierarchy_revision)
    links = sa.Table(
        "exercise_muscle_groups", sa.MetaData(), autoload_with=old_database
    )
    exercise = database_rows(old_database, "exercises")[0]
    old_database.execute(
        links.insert().values(
            exercise_id=exercise["id"], muscle_group_code="chest_upper"
        )
    )
    before = database_rows(old_database, "muscle_groups")

    with pytest.raises(RuntimeError, match="exercise links"):
        downgrade_hierarchy(old_database, hierarchy_revision)

    assert database_rows(old_database, "muscle_groups") == before
    assert "chest_upper" in {
        row["muscle_group_code"]
        for row in database_rows(old_database, "exercise_muscle_groups")
    }


def test_postgres_downgrade_refuses_users_without_data_loss(
    old_database: Connection,
    hierarchy_revision: Script,
) -> None:
    upgrade_hierarchy(old_database, hierarchy_revision)
    insert_user(old_database)

    with pytest.raises(RuntimeError, match="personal data"):
        downgrade_hierarchy(old_database, hierarchy_revision)

    assert len(database_rows(old_database, "muscle_groups")) == 50
    assert len(database_rows(old_database, "users")) == 1


@pytest.fixture(scope="module")
def roles_revision(migration_scripts: ScriptDirectory) -> Script:
    revision = migration_scripts.get_revision(ROLES_REVISION)
    assert revision is not None
    return revision


def test_postgres_roles_upgrade_preserves_exercise_rows_and_replaces_links(
    old_database: Connection, hierarchy_revision: Script, roles_revision: Script
) -> None:
    upgrade_hierarchy(old_database, hierarchy_revision)
    original_exercises = database_rows(old_database, "exercises")

    with Operations.context(MigrationContext.configure(old_database)):
        roles_revision.module.upgrade()

    exercises = database_rows(old_database, "exercises")
    assert exercises == [{**row, "archived_at": None} for row in original_exercises]
    ids_by_code = {row["code"]: row["id"] for row in exercises}
    links = database_rows(old_database, "exercise_muscle_groups")
    assert {row["exercise_id"] for row in links if row["role"] == "primary"} == set(
        ids_by_code.values()
    )
    assert {
        (row["muscle_group_code"], row["role"])
        for row in links
        if row["exercise_id"] == ids_by_code["incline_dumbbell_bench_press"]
    } == {
        ("chest_upper", "primary"),
        ("shoulders_front", "secondary"),
        ("triceps", "secondary"),
    }


@pytest.mark.parametrize("role", [None, "unsupported"])
def test_postgres_roles_upgrade_enforces_role_constraints(
    old_database: Connection,
    hierarchy_revision: Script,
    roles_revision: Script,
    role: str | None,
) -> None:
    upgrade_hierarchy(old_database, hierarchy_revision)
    with Operations.context(MigrationContext.configure(old_database)):
        roles_revision.module.upgrade()

    links = sa.Table(
        "exercise_muscle_groups", sa.MetaData(), autoload_with=old_database
    )
    with pytest.raises(IntegrityError), old_database.begin_nested():
        old_database.execute(
            links.insert().values(
                exercise_id=roles_revision.module.exercise_id_for("crunch"),
                muscle_group_code="back",
                role=role,
            )
        )


def test_postgres_roles_upgrade_refuses_changed_links_before_schema_changes(
    old_database: Connection, hierarchy_revision: Script, roles_revision: Script
) -> None:
    upgrade_hierarchy(old_database, hierarchy_revision)
    links = sa.Table(
        "exercise_muscle_groups", sa.MetaData(), autoload_with=old_database
    )
    old_database.execute(
        links.insert().values(
            exercise_id=roles_revision.module.exercise_id_for("crunch"),
            muscle_group_code="back",
        )
    )
    before = database_rows(old_database, "exercise_muscle_groups")

    with (
        pytest.raises(RuntimeError, match="original exercise muscle links"),
        Operations.context(MigrationContext.configure(old_database)),
    ):
        roles_revision.module.upgrade()

    assert database_rows(old_database, "exercise_muscle_groups") == before
    assert "archived_at" not in {
        column["name"] for column in sa.inspect(old_database).get_columns("exercises")
    }


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ("archive", "archived exercises"),
        ("role", "updated exercise muscle links"),
        ("snapshot", "existing workout snapshots"),
    ],
)
def test_postgres_roles_downgrade_refuses_data_it_cannot_preserve(
    old_database: Connection,
    hierarchy_revision: Script,
    roles_revision: Script,
    change: str,
    message: str,
) -> None:
    upgrade_hierarchy(old_database, hierarchy_revision)
    with Operations.context(MigrationContext.configure(old_database)):
        roles_revision.module.upgrade()

    exercise_id = roles_revision.module.exercise_id_for("crunch")
    metadata = sa.MetaData()
    if change == "archive":
        exercises = sa.Table("exercises", metadata, autoload_with=old_database)
        old_database.execute(
            exercises.update()
            .where(exercises.c.id == exercise_id)
            .values(archived_at=sa.func.now())
        )
    elif change == "role":
        links = sa.Table("exercise_muscle_groups", metadata, autoload_with=old_database)
        old_database.execute(
            links.update()
            .where(links.c.exercise_id == exercise_id)
            .values(role="secondary")
        )
    else:
        insert_user(old_database)
        sessions = sa.Table("workout_sessions", metadata, autoload_with=old_database)
        snapshots = sa.Table(
            "workout_session_exercises", metadata, autoload_with=old_database
        )
        session_id = uuid4()
        old_database.execute(
            sessions.insert().values(
                id=session_id,
                user_id=database_rows(old_database, "users")[0]["id"],
                name="History to keep",
                status="in_progress",
            )
        )
        old_database.execute(
            snapshots.insert().values(
                id=uuid4(),
                session_id=session_id,
                exercise_id=exercise_id,
                position=0,
                exercise_snapshot={"names": {"en": "Crunch"}, "muscle_targets": []},
            )
        )

    tables = ("exercises", "exercise_muscle_groups", "workout_session_exercises")
    before = {name: database_rows(old_database, name) for name in tables}
    with (
        pytest.raises(RuntimeError, match=message),
        Operations.context(MigrationContext.configure(old_database)),
    ):
        roles_revision.module.downgrade()

    assert {name: database_rows(old_database, name) for name in tables} == before
