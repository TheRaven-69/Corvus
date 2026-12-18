from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.db.models.user import User
    from app.db.models.workout_template import WorkoutTemplateExercise


class MuscleGroup(Base):
    __tablename__ = "muscle_groups"
    __table_args__ = (
        CheckConstraint(
            "parent_code IS NULL OR parent_code <> code",
            name="parent_is_not_self",
        ),
        CheckConstraint(
            "sort_order >= 0",
            name="sort_order_non_negative",
        ),
    )

    code: Mapped[str] = mapped_column(
        String(40),
        primary_key=True,
    )
    names: Mapped[dict[str, str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    )
    parent_code: Mapped[str | None] = mapped_column(
        String(40),
        ForeignKey("muscle_groups.code", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    parent: Mapped["MuscleGroup | None"] = relationship(
        remote_side="MuscleGroup.code",
    )
    exercise_targets: Mapped[list["ExerciseMuscleGroup"]] = relationship(
        back_populates="muscle_group",
        passive_deletes="all",
    )


class Exercise(Base):
    __tablename__ = "exercises"
    __table_args__ = (
        CheckConstraint(
            "(owner_user_id IS NULL AND code IS NOT NULL) OR "
            "(owner_user_id IS NOT NULL AND code is NULL)",
            name="ownership_matches_code",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid4,
    )
    owner_user_id: Mapped[UUID | None] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    code: Mapped[str | None] = mapped_column(
        String(80),
        unique=True,
        nullable=True,
    )
    names: Mapped[dict[str, str]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=False,
    )
    muscle_targets: Mapped[list["ExerciseMuscleGroup"]] = relationship(
        back_populates="exercise",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
    )
    archived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    owner: Mapped["User | None"] = relationship(
        back_populates="exercises",
    )
    workout_template_exercises: Mapped[list["WorkoutTemplateExercise"]] = relationship(
        back_populates="exercise",
    )


class ExerciseMuscleGroup(Base):
    __tablename__ = "exercise_muscle_groups"
    __table_args__ = (
        CheckConstraint(
            "role IN ('primary', 'secondary')",
            name="role_allowed",
        ),
    )

    exercise_id: Mapped[UUID] = mapped_column(
        Uuid,
        ForeignKey("exercises.id", ondelete="CASCADE"),
        primary_key=True,
    )
    muscle_group_code: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("muscle_groups.code", ondelete="RESTRICT"),
        primary_key=True,
    )
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    exercise: Mapped["Exercise"] = relationship(
        back_populates="muscle_targets",
    )
    muscle_group: Mapped["MuscleGroup"] = relationship(
        back_populates="exercise_targets",
        lazy="selectin",
    )
