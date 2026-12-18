"""add exercise roles and archive

Revision ID: db1bc1eed9ac
Revises: 5e25f56f8a79
Create Date: 2026-12-14 13:49:55.870602

"""

from collections.abc import Sequence
from uuid import UUID, uuid5

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

# revision identifiers, used by Alembic.
revision: str = "db1bc1eed9ac"
down_revision: str | Sequence[str] | None = "5e25f56f8a79"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EXERCISE_NAMESPACE = UUID("13ff7100-1b07-47e6-9952-84595657fbb3")

LEGACY_TARGETS: dict[str, tuple[str, ...]] = {
    "barbell_bench_press": ("chest", "triceps", "shoulders"),
    "incline_dumbbell_bench_press": ("chest", "triceps", "shoulders"),
    "push_up": ("chest", "triceps", "shoulders"),
    "lat_pulldown": ("back", "biceps"),
    "seated_cable_row": ("back", "biceps"),
    "one_arm_dumbbell_row": ("back", "biceps"),
    "seated_dumbbell_shoulder_press": ("shoulders", "triceps"),
    "dumbbell_lateral_raise": ("shoulders",),
    "dumbbell_curl": ("biceps",),
    "cable_triceps_pushdown": ("triceps",),
    "barbell_squat": ("quadriceps", "glutes"),
    "leg_press": ("quadriceps", "glutes"),
    "romanian_deadlift": ("hamstrings", "glutes"),
    "leg_curl": ("hamstrings",),
    "standing_calf_raise": ("calves",),
    "crunch": ("core",),
}


# Each entry contains (primary targets, secondary targets).
UPDATED_TARGETS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "barbell_bench_press": (("chest",), ("shoulders_front", "triceps")),
    "incline_dumbbell_bench_press": (("chest_upper",), ("shoulders_front", "triceps")),
    "push_up": (("chest",), ("shoulders_front", "triceps")),
    "lat_pulldown": (("back_lats",), ("biceps",)),
    "seated_cable_row": (("back",), ("shoulders_rear", "biceps")),
    "one_arm_dumbbell_row": (("back",), ("shoulders_rear", "biceps")),
    "seated_dumbbell_shoulder_press": (
        ("shoulders_front", "shoulders_side"),
        ("triceps",),
    ),
    "dumbbell_lateral_raise": (("shoulders_side",), ("back_traps",)),
    "dumbbell_curl": (("biceps",), ("forearms_brachioradialis",)),
    "cable_triceps_pushdown": (("triceps",), ()),
    "barbell_squat": (("quadriceps", "glutes_maximus"), ("adductors", "back_erectors")),
    "leg_press": (("quadriceps",), ("glutes",)),
    "romanian_deadlift": (("hamstrings", "glutes_maximus"), ("back_erectors",)),
    "leg_curl": (("hamstrings",), ("calves_gastrocnemius",)),
    "standing_calf_raise": (("calves_gastrocnemius", "calves_soleus"), ()),
    "crunch": (("core_rectus",), ()),
}


def exercise_id_for(code: str) -> UUID:
    return uuid5(EXERCISE_NAMESPACE, code)


EXERCISES = sa.table(
    "exercises",
    sa.column("id", sa.Uuid()),
    sa.column("code", sa.String(80)),
    sa.column("owner_user_id", sa.Uuid()),
    sa.column("archived_at", sa.DateTime(timezone=True)),
)
EXERCISE_MUSCLE_GROUPS = sa.table(
    "exercise_muscle_groups",
    sa.column("exercise_id", sa.Uuid()),
    sa.column("muscle_group_code", sa.String(40)),
    sa.column("role", sa.String(20)),
)


def assert_system_exercise_seed(connection: Connection) -> None:
    expected = {(exercise_id_for(code), code, None) for code in LEGACY_TARGETS}
    actual = {
        (exercise_id, code, owner_id)
        for exercise_id, code, owner_id in connection.execute(
            sa.select(EXERCISES.c.id, EXERCISES.c.code, EXERCISES.c.owner_user_id)
        )
    }

    if actual != expected:
        raise RuntimeError("Expected the original system exercise seed")


def assert_legacy_exercise_seed(connection: Connection) -> None:
    assert_system_exercise_seed(connection)

    expected = {
        (exercise_id_for(code), group_code)
        for code, group_codes in LEGACY_TARGETS.items()
        for group_code in group_codes
    }
    actual = {
        (exercise_id, group_code)
        for exercise_id, group_code in connection.execute(
            sa.select(
                EXERCISE_MUSCLE_GROUPS.c.exercise_id,
                EXERCISE_MUSCLE_GROUPS.c.muscle_group_code,
            )
        )
    }

    if actual != expected:
        raise RuntimeError("Expected the original exercise muscle links")


def assert_no_exercise_snapshots(connection: Connection) -> None:
    snapshots = sa.table("workout_session_exercises")
    query = sa.select(sa.literal(1)).select_from(snapshots).limit(1)
    if connection.scalar(query) is not None:
        raise RuntimeError(
            "Cannot migrate exercise roles with existing workout snapshots"
        )


def build_updated_target_rows(connection: Connection) -> list[dict[str, object]]:
    if UPDATED_TARGETS.keys() != LEGACY_TARGETS.keys():
        raise RuntimeError("Expected updated targets for all system exercises")

    groups = sa.table(
        "muscle_groups",
        sa.column("code", sa.String(40)),
        sa.column("parent_code", sa.String(40)),
    )
    parents = {
        code: parent_code
        for code, parent_code in connection.execute(
            sa.select(groups.c.code, groups.c.parent_code)
        )
    }

    rows: list[dict[str, object]] = []
    for exercise_code, (primary, secondary) in UPDATED_TARGETS.items():
        codes = (*primary, *secondary)
        selected = set(codes)
        if (
            not primary
            or len(selected) != len(codes)
            or not selected <= parents.keys()
            or any(parents[code] in selected for code in codes)
        ):
            raise RuntimeError(f"Invalid muscle targets for {exercise_code}")

        exercise_id = exercise_id_for(exercise_code)
        for role, group_codes in (("primary", primary), ("secondary", secondary)):
            rows.extend(
                {
                    "exercise_id": exercise_id,
                    "muscle_group_code": group_code,
                    "role": role,
                }
                for group_code in group_codes
            )

    return rows


def upgrade() -> None:
    connection = op.get_bind()
    assert_no_exercise_snapshots(connection)
    assert_legacy_exercise_seed(connection)
    rows = build_updated_target_rows(connection)

    op.add_column(
        "exercises",
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "exercise_muscle_groups",
        sa.Column("role", sa.String(20), nullable=True),
    )

    connection.execute(sa.delete(EXERCISE_MUSCLE_GROUPS))
    op.bulk_insert(EXERCISE_MUSCLE_GROUPS, rows)

    op.alter_column(
        "exercise_muscle_groups",
        "role",
        existing_type=sa.String(20),
        nullable=False,
    )
    op.create_check_constraint(
        "role_allowed",
        "exercise_muscle_groups",
        "role IN ('primary', 'secondary')",
    )


def downgrade() -> None:
    connection = op.get_bind()
    assert_no_exercise_snapshots(connection)

    archived = (
        sa.select(EXERCISES.c.id).where(EXERCISES.c.archived_at.is_not(None)).limit(1)
    )
    if connection.scalar(archived) is not None:
        raise RuntimeError("Cannot downgrade with archived exercises")

    assert_system_exercise_seed(connection)

    expected = {
        (row["exercise_id"], row["muscle_group_code"], row["role"])
        for row in build_updated_target_rows(connection)
    }
    actual = {
        (exercise_id, group_code, role)
        for exercise_id, group_code, role in connection.execute(
            sa.select(EXERCISE_MUSCLE_GROUPS)
        )
    }
    if actual != expected:
        raise RuntimeError(
            "Expected the updated exercise muscle links before downgrade"
        )

    legacy_rows = [
        {"exercise_id": exercise_id_for(code), "muscle_group_code": group_code}
        for code, group_codes in LEGACY_TARGETS.items()
        for group_code in group_codes
    ]

    op.alter_column(
        "exercise_muscle_groups",
        "role",
        existing_type=sa.String(20),
        nullable=True,
    )
    connection.execute(sa.delete(EXERCISE_MUSCLE_GROUPS))
    op.bulk_insert(EXERCISE_MUSCLE_GROUPS, legacy_rows)
    op.drop_constraint("role_allowed", "exercise_muscle_groups", type_="check")
    op.drop_column("exercise_muscle_groups", "role")
    op.drop_column("exercises", "archived_at")
