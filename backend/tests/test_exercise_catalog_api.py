from datetime import UTC, datetime

import pytest
from app.db.models import Exercise, ExerciseMuscleGroup, MuscleGroup, User
from app.services import auth as auth_service
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture(autouse=True)
def use_fast_password_hash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        auth_service,
        "hash_password",
        lambda password: "hashed-password",
    )
    monkeypatch.setattr(
        auth_service,
        "verify_password",
        lambda plain_password, password_hash: (
            plain_password == "strong-password" and password_hash == "hashed-password"
        ),
    )


async def authenticated_headers(
    api_client: AsyncClient,
) -> dict[str, str]:
    await api_client.post(
        "/auth/register",
        json={
            "email": "owner@example.com",
            "username": "owner",
            "first_name": "Exercise",
            "last_name": "Owner",
            "password": "strong-password",
        },
    )
    login_response = await api_client.post(
        "/auth/login",
        json={
            "login": "owner@example.com",
            "password": "strong-password",
        },
    )

    return {
        "Authorization": (f"Bearer {login_response.json()['access_token']}"),
    }


@pytest.mark.asyncio
async def test_get_exercises_returns_empty_catalog(
    api_client: AsyncClient,
) -> None:
    headers = await authenticated_headers(api_client)

    response = await api_client.get("/exercises", headers=headers)

    assert response.status_code == 200
    assert response.json() == []


@pytest.mark.asyncio
async def test_get_exercises_returns_only_active_system_and_owned_exercises(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    headers = await authenticated_headers(api_client)
    current_user = (
        await db_session.scalars(select(User).where(User.email == "owner@example.com"))
    ).one()
    other_user = User(
        email="other@example.com",
        username="other",
        first_name="Other",
        last_name="User",
        password_hash="not-a-real-hash",
    )
    chest = MuscleGroup(
        code="chest",
        names={"en": "Chest", "uk": "Груди"},
        sort_order=0,
    )
    upper = MuscleGroup(
        code="chest_upper", names={"en": "Upper chest"}, parent=chest, sort_order=0
    )
    system_exercise = Exercise(
        code="barbell_bench_press",
        names={
            "en": "Barbell bench press",
            "uk": "Жим штанги лежачи",
        },
        muscle_targets=[ExerciseMuscleGroup(muscle_group=upper, role="primary")],
    )
    own_exercise = Exercise(
        owner=current_user,
        code=None,
        names={"uk": "Моя вправа"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=chest, role="primary")],
    )
    other_users_exercise = Exercise(
        owner=other_user,
        code=None,
        names={"uk": "Чужа вправа"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=chest, role="primary")],
    )
    archived_exercise = Exercise(
        owner=current_user,
        names={"uk": "Архівована вправа"},
        archived_at=datetime.now(UTC),
    )

    db_session.add_all(
        [
            other_user,
            system_exercise,
            own_exercise,
            other_users_exercise,
            archived_exercise,
        ]
    )
    await db_session.commit()
    system_id, own_id = str(system_exercise.id), str(own_exercise.id)
    db_session.expunge_all()

    response = await api_client.get("/exercises", headers=headers)

    assert response.status_code == 200
    exercises = {exercise["id"]: exercise for exercise in response.json()}
    assert set(exercises) == {system_id, own_id}
    (target,) = exercises[system_id]["muscle_targets"]
    assert target["role"] == "primary"
    assert target["parent"]["code"] == "chest"


@pytest.mark.parametrize(
    "payload",
    [
        {
            "name": "   ",
            "locale": "uk",
            "muscle_targets": [{"code": "chest", "role": "primary"}],
        },
        {
            "name": "Bench press",
            "locale": "de",
            "muscle_targets": [{"code": "chest", "role": "primary"}],
        },
        {
            "name": "Жим лежачи",
            "locale": "uk",
            "muscle_targets": [],
        },
        {
            "name": "Жим лежачи",
            "locale": "uk",
            "muscle_targets": [
                {"code": "chest", "role": "primary"},
                {"code": "chest", "role": "secondary"},
            ],
        },
    ],
)
@pytest.mark.asyncio
async def test_create_exercise_rejects_invalid_payload(
    api_client: AsyncClient,
    payload: dict[str, object],
) -> None:
    headers = await authenticated_headers(api_client)

    response = await api_client.post(
        "/exercises",
        headers=headers,
        json=payload,
    )

    assert response.status_code == 422
