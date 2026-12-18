"""add muscle group hierarchy

Revision ID: 5e25f56f8a79
Revises: 54819c34e37a
Create Date: 2026-10-14 19:55:01.076313

"""

from collections.abc import Sequence
from uuid import UUID, uuid5

import sqlalchemy as sa
from alembic import op
from sqlalchemy.engine import Connection

# revision identifiers, used by Alembic.
revision: str = "5e25f56f8a79"
down_revision: str | Sequence[str] | None = "54819c34e37a"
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


def exercise_id_for(code: str) -> UUID:
    return uuid5(EXERCISE_NAMESPACE, code)


ROOT_GROUPS: tuple[tuple[str, str, str], ...] = (
    ("chest", "Груди", "Chest"),
    ("back", "Спина", "Back"),
    ("shoulders", "Плечі", "Shoulders"),
    ("biceps", "Біцепс", "Biceps"),
    ("triceps", "Трицепс", "Triceps"),
    ("forearms", "Передпліччя", "Forearms"),
    ("core", "Кор", "Core"),
    ("glutes", "Сідниці", "Glutes"),
    ("quadriceps", "Квадрицепс", "Quadriceps"),
    ("hamstrings", "Задня поверхня стегна", "Hamstrings"),
    ("adductors", "Привідні м’язи стегна", "Hip adductors"),
    ("calves", "Литки", "Calves"),
)
REGION_GROUPS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "chest": (
        ("upper", "Верх грудей", "Upper chest"),
        ("middle", "Середина грудей", "Middle chest"),
        ("lower", "Низ грудей", "Lower chest"),
    ),
    "back": (
        ("lats", "Найширші м’язи спини", "Latissimus dorsi"),
        ("traps", "Трапецієподібні м’язи", "Trapezius"),
        ("rhomboids", "Ромбоподібні м’язи", "Rhomboids"),
        ("erectors", "Розгиначі хребта", "Spinal erectors"),
    ),
    "shoulders": (
        ("front", "Передня дельта", "Anterior deltoid"),
        ("side", "Середня дельта", "Lateral deltoid"),
        ("rear", "Задня дельта", "Posterior deltoid"),
    ),
    "biceps": (
        ("long", "Довга головка", "Long head"),
        ("short", "Коротка головка", "Short head"),
    ),
    "triceps": (
        ("long", "Довга головка", "Long head"),
        ("lateral", "Латеральна головка", "Lateral head"),
        ("medial", "Медіальна головка", "Medial head"),
    ),
    "forearms": (
        ("flexors", "Згиначі зап’ястка", "Wrist flexors"),
        ("extensors", "Розгиначі зап’ястка", "Wrist extensors"),
        ("brachioradialis", "Плечопроменевий м’яз", "Brachioradialis"),
    ),
    "core": (
        ("rectus", "Прямий м’яз живота", "Rectus abdominis"),
        ("obliques", "Косі м’язи живота", "Obliques"),
        ("transverse", "Поперечний м’яз живота", "Transversus abdominis"),
    ),
    "glutes": (
        ("maximus", "Великий сідничний м’яз", "Gluteus maximus"),
        ("medius", "Середній сідничний м’яз", "Gluteus medius"),
        ("minimus", "Малий сідничний м’яз", "Gluteus minimus"),
    ),
    "quadriceps": (
        ("rectus", "Прямий м’яз стегна", "Rectus femoris"),
        ("lateral", "Латеральний широкий м’яз", "Vastus lateralis"),
        ("medial", "Медіальний широкий м’яз", "Vastus medialis"),
        ("intermediate", "Проміжний широкий м’яз", "Vastus intermedius"),
    ),
    "hamstrings": (
        ("biceps_femoris", "Двоголовий м’яз стегна", "Biceps femoris"),
        ("semitendinosus", "Напівсухожилковий м’яз", "Semitendinosus"),
        ("semimembranosus", "Напівперетинчастий м’яз", "Semimembranosus"),
    ),
    "adductors": (
        ("magnus", "Великий привідний м’яз", "Adductor magnus"),
        ("longus", "Довгий привідний м’яз", "Adductor longus"),
        ("brevis", "Короткий привідний м’яз", "Adductor brevis"),
        ("gracilis", "Тонкий м’яз", "Gracilis"),
        ("pectineus", "Гребінчастий м’яз", "Pectineus"),
    ),
    "calves": (
        ("gastrocnemius", "Литковий м’яз", "Gastrocnemius"),
        ("soleus", "Камбалоподібний м’яз", "Soleus"),
    ),
}


def build_muscle_group_rows() -> list[dict[str, object]]:
    root_codes = {code for code, _, _ in ROOT_GROUPS}
    unknown_parents = set(REGION_GROUPS) - root_codes

    if unknown_parents:
        raise ValueError("Region parents must be existing root groups")

    rows: list[dict[str, object]] = [
        {
            "code": code,
            "names": {"uk": uk, "en": en},
            "parent_code": None,
            "sort_order": position,
        }
        for position, (code, uk, en) in enumerate(ROOT_GROUPS)
    ]

    for parent_code, regions in REGION_GROUPS.items():
        rows.extend(
            {
                "code": f"{parent_code}_{suffix}",
                "names": {"uk": uk, "en": en},
                "parent_code": parent_code,
                "sort_order": position,
            }
            for position, (suffix, uk, en) in enumerate(regions)
        )

    codes = [row["code"] for row in rows]

    if len(codes) != len(set(codes)):
        raise ValueError("Muscle group codes must be unique")

    return rows


def assert_no_personal_data(connection: Connection) -> None:
    error_message = (
        "This migration requires a database without personal data. "
        "Prepare the local Corvus development database separately "
        "before retrying."
    )

    personal_tables = (
        "users",
        "auth_sessions",
        "workout_templates",
        "workout_template_exercises",
        "workout_template_sets",
        "workout_sessions",
        "workout_session_exercises",
        "workout_session_sets",
    )

    for table_name in personal_tables:
        query = sa.select(sa.literal(1)).select_from(sa.table(table_name)).limit(1)

        if connection.scalar(query) is not None:
            raise RuntimeError(error_message)

    exercises = sa.table(
        "exercises",
        sa.column("owner_user_id"),
    )
    query = (
        sa.select(sa.literal(1))
        .select_from(exercises)
        .where(exercises.c.owner_user_id.is_not(None))
        .limit(1)
    )

    if connection.scalar(query) is not None:
        raise RuntimeError(error_message)


def assert_hierarchy_can_downgrade(connection: Connection) -> None:
    assert_no_personal_data(connection)

    groups = sa.table(
        "muscle_groups",
        sa.column("code", sa.String(40)),
        sa.column("names", sa.JSON()),
        sa.column("parent_code", sa.String(40)),
        sa.column("sort_order", sa.Integer()),
    )

    expected_rows = {row["code"]: row for row in build_muscle_group_rows()}
    current_rows = {
        row["code"]: dict(row)
        for row in connection.execute(sa.select(groups)).mappings()
    }

    if current_rows != expected_rows:
        raise RuntimeError("Expected unchanged muscle group seed before downgrade")

    old_codes = {code for code, _, _ in ROOT_GROUPS} - {"forearms", "adductors"}
    removed_codes = set(expected_rows) - old_codes

    links = sa.table(
        "exercise_muscle_groups",
        sa.column("muscle_group_code", sa.String(40)),
    )
    query = (
        sa.select(sa.literal(1))
        .select_from(links)
        .where(links.c.muscle_group_code.in_(removed_codes))
        .limit(1)
    )

    if connection.scalar(query) is not None:
        raise RuntimeError("Restore original exercise links before hierarchy downgrade")


def upgrade() -> None:
    connection = op.get_bind()
    assert_no_personal_data(connection)
    rows = build_muscle_group_rows()

    groups = sa.table(
        "muscle_groups",
        sa.column("code", sa.String(40)),
        sa.column("names", sa.JSON()),
        sa.column("parent_code", sa.String(40)),
        sa.column("sort_order", sa.Integer()),
    )

    existing_codes = set(connection.scalars(sa.select(groups.c.code)))
    expected_codes = {code for code, _, _ in ROOT_GROUPS} - {"forearms", "adductors"}

    if existing_codes != expected_codes:
        raise RuntimeError(
            "Expected the original ten muscle groups before this migration"
        )

    op.add_column(
        "muscle_groups",
        sa.Column("parent_code", sa.String(40), nullable=True),
    )
    op.add_column(
        "muscle_groups",
        sa.Column("sort_order", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_muscle_groups_parent_code_muscle_groups",
        "muscle_groups",
        "muscle_groups",
        ["parent_code"],
        ["code"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_muscle_groups_parent_code",
        "muscle_groups",
        ["parent_code"],
    )

    for row in rows:
        if row["code"] in existing_codes:
            statement = (
                sa.update(groups).where(groups.c.code == row["code"]).values(**row)
            )
        else:
            statement = sa.insert(groups).values(**row)

        connection.execute(statement)

    op.alter_column(
        "muscle_groups",
        "sort_order",
        existing_type=sa.Integer(),
        nullable=False,
    )
    op.create_check_constraint(
        "parent_is_not_self",
        "muscle_groups",
        "parent_code IS NULL OR parent_code <> code",
    )
    op.create_check_constraint(
        "sort_order_non_negative",
        "muscle_groups",
        "sort_order >= 0",
    )


def downgrade() -> None:
    connection = op.get_bind()
    assert_hierarchy_can_downgrade(connection)

    groups = sa.table(
        "muscle_groups",
        sa.column("code", sa.String(40)),
        sa.column("names", sa.JSON()),
        sa.column("parent_code", sa.String(40)),
    )

    connection.execute(sa.delete(groups).where(groups.c.parent_code.is_not(None)))
    connection.execute(
        sa.delete(groups).where(groups.c.code.in_(["forearms", "adductors"]))
    )

    old_names = {
        "core": {"uk": "М’язи кора", "en": "Core"},
        "glutes": {"uk": "Сідничні м’язи", "en": "Glutes"},
        "calves": {"uk": "Литкові м’язи", "en": "Calves"},
    }

    for code, names in old_names.items():
        connection.execute(
            sa.update(groups).where(groups.c.code == code).values(names=names)
        )

    op.drop_constraint(
        "parent_is_not_self",
        "muscle_groups",
        type_="check",
    )
    op.drop_constraint(
        "sort_order_non_negative",
        "muscle_groups",
        type_="check",
    )
    op.drop_index(
        "ix_muscle_groups_parent_code",
        table_name="muscle_groups",
    )
    op.drop_constraint(
        "fk_muscle_groups_parent_code_muscle_groups",
        "muscle_groups",
        type_="foreignkey",
    )
    op.drop_column("muscle_groups", "sort_order")
    op.drop_column("muscle_groups", "parent_code")
