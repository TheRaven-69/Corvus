from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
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
    access_token = login_response.json()["access_token"]

    return {
        "Authorization": f"Bearer {access_token}",
    }


@pytest.mark.asyncio
async def test_get_muscle_groups_returns_catalog(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    chest = MuscleGroup(
        code="chest", names={"en": "Chest", "uk": "Груди"}, sort_order=0
    )
    db_session.add(
        MuscleGroup(
            code="chest_upper",
            names={"en": "Upper chest", "uk": "Верх грудей"},
            parent=chest,
            sort_order=0,
        )
    )
    await db_session.commit()

    headers = await authenticated_headers(api_client)

    response = await api_client.get(
        "/muscle-groups",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "code": "chest",
            "names": {"en": "Chest", "uk": "Груди"},
            "parent_code": None,
            "sort_order": 0,
        },
        {
            "code": "chest_upper",
            "names": {"en": "Upper chest", "uk": "Верх грудей"},
            "parent_code": "chest",
            "sort_order": 0,
        },
    ]


@pytest.mark.asyncio
async def test_create_exercise_returns_and_persists_exercise(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    chest = MuscleGroup(
        code="chest", names={"en": "Chest", "uk": "Груди"}, sort_order=0
    )
    db_session.add_all(
        [
            MuscleGroup(
                code="chest_upper",
                names={"en": "Upper chest", "uk": "Верх грудей"},
                parent=chest,
                sort_order=0,
            ),
            MuscleGroup(
                code="triceps",
                names={"en": "Triceps", "uk": "Трицепс"},
                sort_order=4,
            ),
        ]
    )
    await db_session.commit()

    headers = await authenticated_headers(api_client)

    response = await api_client.post(
        "/exercises",
        headers=headers,
        json={
            "name": "  Жим гантелей  ",
            "locale": "uk",
            "muscle_targets": [
                {"code": "triceps", "role": "secondary"},
                {"code": "chest_upper", "role": "primary"},
            ],
        },
    )

    assert response.status_code == 201

    body = response.json()

    assert body["code"] is None
    assert body["names"] == {
        "uk": "Жим гантелей",
    }
    assert body["archived_at"] is None
    assert body["muscle_targets"] == [
        {
            "code": "chest_upper",
            "role": "primary",
            "names": {"en": "Upper chest", "uk": "Верх грудей"},
            "sort_order": 0,
            "parent": {
                "code": "chest",
                "names": {"en": "Chest", "uk": "Груди"},
                "sort_order": 0,
            },
        },
        {
            "code": "triceps",
            "role": "secondary",
            "names": {"en": "Triceps", "uk": "Трицепс"},
            "sort_order": 4,
            "parent": None,
        },
    ]
    assert "muscle_groups" not in body
    assert "id" in body
    assert "created_at" in body
    assert "updated_at" in body

    stored_exercise = (
        await db_session.scalars(
            select(Exercise),
        )
    ).one()

    assert str(stored_exercise.id) == body["id"]
    assert stored_exercise.names == {
        "uk": "Жим гантелей",
    }


@pytest.mark.asyncio
async def test_create_exercise_rejects_unknown_muscle_groups(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    db_session.add(
        MuscleGroup(
            code="chest",
            names={"en": "Chest", "uk": "Груди"},
            sort_order=0,
        )
    )
    await db_session.commit()

    headers = await authenticated_headers(api_client)

    response = await api_client.post(
        "/exercises",
        headers=headers,
        json={
            "name": "Політ",
            "locale": "uk",
            "muscle_targets": [
                {"code": "chest", "role": "primary"},
                {"code": "wings", "role": "secondary"},
            ],
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Unknown muscle groups: wings",
    }

    stored_exercises = (
        await db_session.scalars(
            select(Exercise),
        )
    ).all()

    assert stored_exercises == []


@pytest.mark.asyncio
async def test_create_exercise_rejects_muscle_group_with_its_subgroup(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    chest = MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0)
    db_session.add(
        MuscleGroup(
            code="chest_upper",
            names={"en": "Upper chest"},
            parent=chest,
            sort_order=0,
        )
    )
    await db_session.commit()
    headers = await authenticated_headers(api_client)

    response = await api_client.post(
        "/exercises",
        headers=headers,
        json={
            "name": "Incline press",
            "locale": "en",
            "muscle_targets": [
                {"code": "chest_upper", "role": "primary"},
                {"code": "chest", "role": "secondary"},
            ],
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Cannot select both muscle group chest and subgroup chest_upper"
    )
    assert list(await db_session.scalars(select(Exercise))) == []


@pytest.mark.asyncio
async def test_exercise_endpoints_require_authentication(
    api_client: AsyncClient,
) -> None:
    responses = [
        await api_client.get("/muscle-groups"),
        await api_client.get("/exercises"),
        await api_client.post(
            "/exercises",
            json={
                "name": "Жим гантелей",
                "locale": "uk",
                "muscle_targets": [{"code": "chest", "role": "primary"}],
            },
        ),
        await api_client.patch(
            f"/exercises/{uuid4()}",
            json={"name": "New name", "locale": "en"},
        ),
        await api_client.delete(f"/exercises/{uuid4()}"),
        await api_client.post(f"/exercises/{uuid4()}/copy"),
    ]

    for response in responses:
        assert response.status_code == 401, (
            response.request.method,
            response.request.url.path,
            response.status_code,
            response.text,
        )


@pytest_asyncio.fixture
async def exercise_api_context(
    api_client: AsyncClient,
    db_session: AsyncSession,
) -> tuple[dict[str, str], dict[str, UUID]]:
    headers = await authenticated_headers(api_client)
    owner = (await db_session.scalars(select(User))).one()
    other = User(
        email="other@example.com",
        username="other_owner",
        first_name="Other",
        last_name="Owner",
        password_hash="not-a-real-password-hash",
    )
    chest = MuscleGroup(code="chest", names={"en": "Chest"}, sort_order=0)
    upper = MuscleGroup(
        code="chest_upper", names={"en": "Upper chest"}, sort_order=0, parent=chest
    )
    own = Exercise(
        owner=owner,
        names={"uk": "Мій жим", "en": "My press"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=chest, role="primary")],
    )
    system = Exercise(
        code="bench_press",
        names={"en": "Bench press", "uk": "Жим лежачи"},
        muscle_targets=[ExerciseMuscleGroup(muscle_group=chest, role="primary")],
    )
    foreign = Exercise(owner=other, names={"en": "Private press"})
    archived = Exercise(
        owner=owner, names={"en": "Archived press"}, archived_at=datetime.now(UTC)
    )
    db_session.add_all([upper, own, system, foreign, archived])
    await db_session.commit()
    ids = {
        "own": own.id,
        "system": system.id,
        "foreign": foreign.id,
        "archived": archived.id,
        "missing": uuid4(),
    }
    db_session.expunge_all()
    return headers, ids


@pytest.mark.asyncio
async def test_patch_exercise_returns_updated_exercise_with_same_id(
    api_client: AsyncClient,
    exercise_api_context: tuple[dict[str, str], dict[str, UUID]],
) -> None:
    headers, ids = exercise_api_context
    response = await api_client.patch(
        f"/exercises/{ids['own']}",
        headers=headers,
        json={
            "name": "  Жим на похилій лаві  ",
            "locale": "uk",
            "muscle_targets": [{"code": "chest_upper", "role": "primary"}],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(ids["own"])
    assert body["names"] == {"uk": "Жим на похилій лаві", "en": "My press"}
    assert body["archived_at"] is None
    (target,) = body["muscle_targets"]
    assert target["code"] == "chest_upper"
    assert target["role"] == "primary"
    assert target["parent"]["code"] == "chest"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exercise", "status_code", "detail"),
    [
        ("system", 403, "System exercises cannot be modified"),
        ("foreign", 404, "Exercise not found"),
        ("missing", 404, "Exercise not found"),
        ("archived", 409, "Archived exercises cannot be edited"),
    ],
)
async def test_patch_exercise_rejects_unavailable_exercises(
    api_client: AsyncClient,
    exercise_api_context: tuple[dict[str, str], dict[str, UUID]],
    exercise: str,
    status_code: int,
    detail: str,
) -> None:
    headers, ids = exercise_api_context
    response = await api_client.patch(
        f"/exercises/{ids[exercise]}",
        headers=headers,
        json={"name": "New name", "locale": "en"},
    )

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payload", "detail"),
    [
        ({}, None),
        (
            {"muscle_targets": [{"code": "unknown", "role": "primary"}]},
            "Unknown muscle groups: unknown",
        ),
        (
            {
                "muscle_targets": [
                    {"code": "chest", "role": "primary"},
                    {"code": "chest_upper", "role": "secondary"},
                ]
            },
            "Cannot select both muscle group chest and subgroup chest_upper",
        ),
    ],
)
async def test_patch_exercise_rejects_invalid_changes(
    api_client: AsyncClient,
    exercise_api_context: tuple[dict[str, str], dict[str, UUID]],
    payload: dict[str, object],
    detail: str | None,
) -> None:
    headers, ids = exercise_api_context
    response = await api_client.patch(
        f"/exercises/{ids['own']}", headers=headers, json=payload
    )

    assert response.status_code == 422
    if detail is not None:
        assert response.json() == {"detail": detail}


@pytest.mark.asyncio
async def test_delete_exercise_archives_once_and_hides_it_from_catalog(
    api_client: AsyncClient,
    db_session: AsyncSession,
    exercise_api_context: tuple[dict[str, str], dict[str, UUID]],
) -> None:
    headers, ids = exercise_api_context
    exercise_id = ids["own"]
    path = f"/exercises/{exercise_id}"

    response = await api_client.delete(path, headers=headers)

    assert response.status_code == 204
    assert response.content == b""
    db_session.expunge_all()
    saved = await db_session.get(Exercise, exercise_id)
    assert saved is not None and saved.archived_at is not None
    archived_at, updated_at = saved.archived_at, saved.updated_at
    (target,) = saved.muscle_targets
    assert (target.muscle_group_code, target.role) == ("chest", "primary")

    repeated = await api_client.delete(path, headers=headers)

    assert repeated.status_code == 204
    assert repeated.content == b""
    db_session.expunge_all()
    saved = await db_session.get(Exercise, exercise_id)
    assert saved is not None
    assert (saved.archived_at, saved.updated_at) == (archived_at, updated_at)

    catalog = await api_client.get("/exercises", headers=headers)
    assert catalog.status_code == 200
    assert str(exercise_id) not in {exercise["id"] for exercise in catalog.json()}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exercise", "status_code", "detail"),
    [
        ("system", 403, "System exercises cannot be modified"),
        ("foreign", 404, "Exercise not found"),
        ("missing", 404, "Exercise not found"),
    ],
)
async def test_delete_exercise_rejects_unavailable_exercises(
    api_client: AsyncClient,
    exercise_api_context: tuple[dict[str, str], dict[str, UUID]],
    exercise: str,
    status_code: int,
    detail: str,
) -> None:
    headers, ids = exercise_api_context
    response = await api_client.delete(f"/exercises/{ids[exercise]}", headers=headers)

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}


@pytest.mark.asyncio
@pytest.mark.parametrize("body", ["absent", "empty", "overrides"])
async def test_copy_exercise_returns_new_custom_exercise(
    api_client: AsyncClient,
    exercise_api_context: tuple[dict[str, str], dict[str, UUID]],
    body: str,
) -> None:
    headers, ids = exercise_api_context
    path = f"/exercises/{ids['system']}/copy"
    if body == "absent":
        response = await api_client.post(path, headers=headers)
    else:
        payload = (
            {
                "name": "Incline press",
                "locale": "en",
                "muscle_targets": [{"code": "chest_upper", "role": "primary"}],
            }
            if body == "overrides"
            else {}
        )
        response = await api_client.post(path, headers=headers, json=payload)

    assert response.status_code == 201
    copied = response.json()
    assert copied["id"] != str(ids["system"])
    assert copied["code"] is None and copied["archived_at"] is None
    assert copied["names"] == {
        "en": "Incline press" if body == "overrides" else "Bench press",
        "uk": "Жим лежачи",
    }
    (target,) = copied["muscle_targets"]
    assert target["code"] == ("chest_upper" if body == "overrides" else "chest")
    assert target["role"] == "primary"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("exercise", "status_code", "detail"),
    [
        ("own", 409, "Only system exercises can be copied"),
        ("foreign", 404, "Exercise not found"),
        ("missing", 404, "Exercise not found"),
    ],
)
async def test_copy_exercise_rejects_unavailable_sources(
    api_client: AsyncClient,
    exercise_api_context: tuple[dict[str, str], dict[str, UUID]],
    exercise: str,
    status_code: int,
    detail: str,
) -> None:
    headers, ids = exercise_api_context
    response = await api_client.post(
        f"/exercises/{ids[exercise]}/copy", headers=headers
    )

    assert response.status_code == status_code
    assert response.json() == {"detail": detail}


@pytest.mark.asyncio
async def test_copy_exercise_rejects_unknown_muscle_target(
    api_client: AsyncClient,
    exercise_api_context: tuple[dict[str, str], dict[str, UUID]],
) -> None:
    headers, ids = exercise_api_context
    response = await api_client.post(
        f"/exercises/{ids['system']}/copy",
        headers=headers,
        json={"muscle_targets": [{"code": "unknown", "role": "primary"}]},
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "Unknown muscle groups: unknown"}


@pytest.mark.asyncio
async def test_copy_exercise_rejects_json_null_body(
    api_client: AsyncClient,
    exercise_api_context: tuple[dict[str, str], dict[str, UUID]],
) -> None:
    headers, ids = exercise_api_context
    response = await api_client.post(
        f"/exercises/{ids['system']}/copy",
        headers={**headers, "Content-Type": "application/json"},
        content=b"null",
    )

    assert response.status_code == 422
