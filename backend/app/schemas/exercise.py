from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.db.models import ExerciseMuscleGroup


class MuscleTargetInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(
        min_length=1,
        max_length=40,
    )
    role: Literal["primary", "secondary"]


class ExerciseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    locale: Literal["en", "uk"]
    muscle_targets: list[MuscleTargetInput] = Field(
        min_length=1,
        max_length=50,
    )

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: object) -> object:
        if isinstance(value, str):
            return value.strip()

        return value

    @field_validator("muscle_targets")
    @classmethod
    def validate_muscle_targets(
        cls,
        value: list[MuscleTargetInput],
    ) -> list[MuscleTargetInput]:
        codes = [target.code for target in value]

        if len(codes) != len(set(codes)):
            raise ValueError("Muscle target codes must be unique")

        if not any(target.role == "primary" for target in value):
            raise ValueError("At least one primary muscle target is required")

        return value


class ExerciseUpdate(ExerciseCreate):
    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
    )
    locale: Literal["en", "uk"] | None = None
    muscle_targets: list[MuscleTargetInput] | None = Field(
        default=None,
        min_length=1,
        max_length=50,
    )

    @model_validator(mode="before")
    @classmethod
    def validate_update(cls, data: object) -> object:
        if not isinstance(data, dict):
            return data

        if not data:
            raise ValueError("At least one field must be provided")

        if any(value is None for value in data.values()):
            raise ValueError("Exercise update fields must not be null")

        if ("name" in data) != ("locale" in data):
            raise ValueError("Name and locale must be provided together")

        return data


class ExerciseCopy(ExerciseUpdate):
    @model_validator(mode="before")
    @classmethod
    def validate_update(
        cls,
        data: object,
    ) -> object:
        if isinstance(data, dict) and not data:
            return data

        return super().validate_update(data)


class MuscleGroupRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    names: dict[str, str]
    parent_code: str | None
    sort_order: int = Field(ge=0)


class MuscleGroupParentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    names: dict[str, str]
    sort_order: int = Field(ge=0)


class MuscleTargetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    role: Literal["primary", "secondary"]
    names: dict[str, str]
    sort_order: int = Field(ge=0)
    parent: MuscleGroupParentRead | None

    @model_validator(mode="before")
    @classmethod
    def from_exercise_link(cls, data: object) -> object:
        if not isinstance(data, ExerciseMuscleGroup):
            return data

        group = data.muscle_group
        return {
            "code": group.code,
            "role": data.role,
            "names": group.names,
            "sort_order": group.sort_order,
            "parent": group.parent,
        }


def muscle_target_sort_key(target: MuscleTargetRead) -> tuple[int, str, int, str]:
    root = target.parent or target
    return root.sort_order, root.code, target.sort_order, target.code


class ExerciseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str | None
    names: dict[str, str]
    muscle_targets: list[MuscleTargetRead]
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @field_validator("muscle_targets")
    @classmethod
    def sort_muscle_targets(
        cls, targets: list[MuscleTargetRead]
    ) -> list[MuscleTargetRead]:
        return sorted(targets, key=muscle_target_sort_key)
