from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import CurrentUser
from app.api.dependencies.database import get_db_session
from app.db.models import Exercise, MuscleGroup
from app.schemas.exercise import (
    ExerciseCopy,
    ExerciseCreate,
    ExerciseRead,
    ExerciseUpdate,
    MuscleGroupRead,
)
from app.services import exercise as exercise_service
from app.services.exceptions.exercise import (
    ArchivedExerciseError,
    ConflictingMuscleGroupsError,
    ExerciseCopyNotAllowedError,
    ExerciseNotFoundError,
    SystemExerciseModificationError,
    UnknownMuscleGroupsError,
)

router = APIRouter(tags=["exercises"])

DatabaseSession = Annotated[
    AsyncSession,
    Depends(get_db_session),
]


@router.get(
    "/muscle-groups",
    response_model=list[MuscleGroupRead],
)
async def get_muscle_groups(
    current_user: CurrentUser,
    session: DatabaseSession,
) -> list[MuscleGroup]:
    return await exercise_service.list_muscle_groups(
        session,
    )


@router.get(
    "/exercises",
    response_model=list[ExerciseRead],
)
async def get_exercises(
    current_user: CurrentUser,
    session: DatabaseSession,
) -> list[Exercise]:
    return await exercise_service.list_visible_exercises(
        session,
        current_user.id,
    )


@router.post(
    "/exercises",
    response_model=ExerciseRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_exercise(
    data: ExerciseCreate,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> Exercise:
    try:
        return await exercise_service.create_custom_exercise(
            session,
            user_id=current_user.id,
            data=data,
        )
    except (ConflictingMuscleGroupsError, UnknownMuscleGroupsError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error


@router.patch("/exercises/{exercise_id}", response_model=ExerciseRead)
async def update_exercise(
    exercise_id: UUID,
    data: ExerciseUpdate,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> Exercise:
    try:
        return await exercise_service.update_custom_exercise(
            session,
            user_id=current_user.id,
            exercise_id=exercise_id,
            data=data,
        )
    except ExerciseNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except SystemExerciseModificationError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error
    except ArchivedExerciseError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except (ConflictingMuscleGroupsError, UnknownMuscleGroupsError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error


@router.delete(
    "/exercises/{exercise_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_exercise(
    exercise_id: UUID,
    current_user: CurrentUser,
    session: DatabaseSession,
) -> Response:
    try:
        await exercise_service.archive_custom_exercise(
            session,
            user_id=current_user.id,
            exercise_id=exercise_id,
        )
    except ExerciseNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except SystemExerciseModificationError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        ) from error

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/exercises/{exercise_id}/copy",
    response_model=ExerciseRead,
    status_code=status.HTTP_201_CREATED,
)
async def copy_exercise(
    exercise_id: UUID,
    request: Request,
    current_user: CurrentUser,
    session: DatabaseSession,
    data: ExerciseCopy | None = None,
) -> Exercise:
    if data is None:
        if await request.body():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Copy request body must be an object",
            )
        data = ExerciseCopy()

    try:
        return await exercise_service.copy_system_exercise(
            session,
            user_id=current_user.id,
            exercise_id=exercise_id,
            data=data,
        )
    except ExerciseNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except ExerciseCopyNotAllowedError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    except (ConflictingMuscleGroupsError, UnknownMuscleGroupsError) as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(error),
        ) from error
