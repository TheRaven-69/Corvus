from collections import defaultdict
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import Script, ScriptDirectory
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError

BACKEND_DIR = Path(__file__).resolve().parents[1]
SEED_REVISION = "54819c34e37a"


@pytest.fixture(scope="module")
def seed_revision() -> Script:
    scripts = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini")))
    seed = scripts.get_revision(SEED_REVISION)
    assert seed is not None
    return seed


@pytest.fixture
def historical_connection(seed_revision: Script) -> Iterator[Connection]:
    scripts = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini")))
    engine = sa.create_engine("sqlite:///:memory:")
    try:
        with engine.begin() as connection:
            sqlite_connection = connection.connection.driver_connection
            sqlite_connection.create_function(
                "now", 0, lambda: datetime.now(UTC).isoformat()
            )
            connection.exec_driver_sql("PRAGMA foreign_keys=ON")
            with Operations.context(MigrationContext.configure(connection)):
                previous = list(
                    scripts.iterate_revisions(seed_revision.down_revision, "base")
                )
                for revision in reversed(previous):
                    revision.module.upgrade()
            yield connection
    finally:
        engine.dispose()


def run_seed(connection: Connection, seed: Script, direction: str) -> None:
    with Operations.context(MigrationContext.configure(connection)):
        getattr(seed.module, direction)()


def historical_table(connection: Connection, name: str, *uuid_columns: str) -> sa.Table:
    # SQLite reflection reports UUID columns as CHAR and loses UUID conversion.
    def restore_uuid(
        _inspector: object, table: sa.Table, column: dict[str, object]
    ) -> None:
        if table.name == name and column["name"] in uuid_columns:
            column["type"] = sa.Uuid()

    return sa.Table(
        name,
        sa.MetaData(),
        autoload_with=connection,
        listeners=[("column_reflect", restore_uuid)],
    )


def insert_owner(connection: Connection) -> UUID:
    users = historical_table(connection, "users", "id")
    owner_id = uuid4()
    connection.execute(
        users.insert().values(
            id=owner_id,
            email="seed@example.com",
            username="seed_owner",
            first_name="Seed",
            last_name="Owner",
            password_hash="not-a-real-hash",
        )
    )
    return owner_id


def test_seed_upgrade_and_downgrade_preserve_unrelated_data(
    historical_connection: Connection, seed_revision: Script
) -> None:
    connection = historical_connection
    exercises = historical_table(connection, "exercises", "id", "owner_user_id")
    links = historical_table(connection, "exercise_muscle_groups", "exercise_id")
    groups = historical_table(connection, "muscle_groups")
    owner_id = insert_owner(connection)
    custom_id, unrelated_id = uuid4(), uuid4()
    connection.execute(
        exercises.insert(),
        [
            {
                "id": custom_id,
                "owner_user_id": owner_id,
                "code": None,
                "names": {"uk": "Власна вправа"},
            },
            {
                "id": unrelated_id,
                "owner_user_id": None,
                "code": "unrelated",
                "names": {"en": "Other exercise"},
            },
        ],
    )
    unrelated_ids = {custom_id, unrelated_id}

    run_seed(connection, seed_revision, "upgrade")

    seeded = (
        connection.execute(
            sa.select(exercises).where(exercises.c.id.not_in(unrelated_ids))
        )
        .mappings()
        .all()
    )
    assert len(seeded) == 16
    assert len({item["code"] for item in seeded}) == 16
    links_by_id: dict[UUID, set[str]] = defaultdict(set)
    for exercise_id, group_code in connection.execute(sa.select(links)):
        links_by_id[exercise_id].add(group_code)
    expected = {
        code: (uk, en, set(codes))
        for code, uk, en, codes in seed_revision.module.BASIC_EXERCISES
    }
    for item in seeded:
        uk, en, codes = expected[item["code"]]
        assert item["id"] == seed_revision.module.exercise_id_for(item["code"])
        assert item["owner_user_id"] is None
        assert item["names"] == {"uk": uk, "en": en}
        assert all(name.strip() == name and name for name in item["names"].values())
        assert item["created_at"] is not None and item["updated_at"] is not None
        assert links_by_id[item["id"]] == codes

    run_seed(connection, seed_revision, "downgrade")

    assert set(connection.scalars(sa.select(exercises.c.id))) == unrelated_ids
    assert connection.scalar(sa.select(sa.func.count()).select_from(links)) == 0
    assert connection.scalar(sa.select(sa.func.count()).select_from(groups)) == 10

    run_seed(connection, seed_revision, "upgrade")
    assert set(connection.scalars(sa.select(exercises.c.id))) == unrelated_ids | {
        item["id"] for item in seeded
    }


def test_seed_downgrade_rejects_template_references_without_partial_deletion(
    historical_connection: Connection, seed_revision: Script
) -> None:
    connection = historical_connection
    owner_id = insert_owner(connection)
    templates = historical_table(connection, "workout_templates", "id", "user_id")
    template_items = historical_table(
        connection, "workout_template_exercises", "id", "template_id", "exercise_id"
    )
    exercises = historical_table(connection, "exercises", "id")
    links = historical_table(connection, "exercise_muscle_groups", "exercise_id")
    run_seed(connection, seed_revision, "upgrade")
    template_id = uuid4()
    connection.execute(
        templates.insert().values(
            id=template_id, user_id=owner_id, name="Keep template"
        )
    )
    connection.execute(
        template_items.insert().values(
            id=uuid4(),
            template_id=template_id,
            exercise_id=seed_revision.module.exercise_id_for("crunch"),
            position=0,
        )
    )
    link_count = connection.scalar(sa.select(sa.func.count()).select_from(links))
    with pytest.raises(IntegrityError), connection.begin_nested():
        run_seed(connection, seed_revision, "downgrade")

    assert connection.scalar(sa.select(sa.func.count()).select_from(exercises)) == 16
    assert (
        connection.scalar(sa.select(sa.func.count()).select_from(links)) == link_count
    )
    assert (
        connection.scalar(sa.select(sa.func.count()).select_from(template_items)) == 1
    )


def test_seed_downgrade_preserves_completed_session_snapshot(
    historical_connection: Connection, seed_revision: Script
) -> None:
    connection = historical_connection
    owner_id = insert_owner(connection)
    sessions = historical_table(connection, "workout_sessions", "id", "user_id")
    items = historical_table(
        connection, "workout_session_exercises", "id", "session_id", "exercise_id"
    )
    run_seed(connection, seed_revision, "upgrade")
    snapshot = {
        "names": {"en": "Crunch", "uk": "Скручування"},
        "muscle_groups": ["core"],
    }
    instant = datetime(2026, 9, 16, tzinfo=UTC)
    session_id, item_id = uuid4(), uuid4()
    connection.execute(
        sessions.insert().values(
            id=session_id,
            user_id=owner_id,
            name="History",
            status="completed",
            started_at=instant,
            completed_at=instant,
        )
    )
    connection.execute(
        items.insert().values(
            id=item_id,
            session_id=session_id,
            position=0,
            exercise_id=seed_revision.module.exercise_id_for("crunch"),
            exercise_snapshot=snapshot,
        )
    )

    run_seed(connection, seed_revision, "downgrade")

    saved = (
        connection.execute(sa.select(items).where(items.c.id == item_id))
        .mappings()
        .one()
    )
    assert saved["exercise_id"] is None
    assert saved["exercise_snapshot"] == snapshot
