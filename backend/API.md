# Corvus API usage

Base URL: `http://localhost:8000` by default, without an `/api` prefix.
See [README.md](README.md) for the full route inventory and setup.
Interactive schemas are at `/docs`; the generated contract is `/openapi.json`.

## Authentication in Swagger

Register with `email`, `username`, `first_name`, `last_name`, and `password`.
Registration returns 201 but does not sign in automatically. Login accepts an
email or username in `login`:

```json
{"login": "owner@example.com", "password": "your-password"}
```

Copy `access_token` from the login response into **Authorize**, without `Bearer`.
Other clients send `Authorization: Bearer <access_token>`.
The refresh token is an HttpOnly cookie scoped to `/auth`, not a token to paste
into Authorize. Browser clients use `credentials: "include"` for cookies.
`POST /auth/refresh` rotates the session and issues a new access token; replace
the access token in Swagger after refreshing. Logout revokes the refresh session
and clears the cookie, returning 204.

## Exercise catalog

`GET /muscle-groups` returns a flat catalog of 12 root groups and 38 regions.
Each object has `code`, localized `names`, `parent_code` (null for roots), and
`sort_order`. `GET /exercises` returns active system exercises and the current
user's active personal exercises.
Both require authentication. To create a personal exercise, POST to `/exercises`:

```json
{
  "name": "Dumbbell bench press",
  "locale": "en",
  "muscle_targets": [
    {"code": "chest", "role": "primary"},
    {"code": "triceps", "role": "secondary"}
  ]
}
```

Use codes actually present in your database. Names are nonblank, trimmed, and
limited to 120 characters. Locale is `en` or `uk`. Provide 1–50 unique targets,
including at least one with `role: "primary"`. A root and its regions cannot be
selected together. Unknown codes, duplicate codes, invalid roles, and invalid
root/region combinations return 422. No owner ID is accepted.

Success returns 201 and an `ExerciseRead` with `id`, nullable `code`, `names`,
`muscle_targets`, `archived_at`, `created_at`, and `updated_at`. Each target
includes `code`, `role`, localized `names`, `sort_order`, and `parent`. The parent
is null for a root, or an object containing `code`, `names`, and `sort_order`.

`PATCH /exercises/{exercise_id}` accepts `name` and `locale` together and/or
`muscle_targets`. Updating names preserves the other locale. A supplied targets
list replaces the entire previous list. Empty requests and explicit nulls
return 422. Success returns the same exercise ID and the updated representation.

`POST /exercises/{exercise_id}/copy` creates an independent personal exercise
from a system exercise. Send an empty body or `{}` to copy all names and
targets, or supply overrides using the PATCH shape. Success returns 201 and a
new ID with `code: null` and `archived_at: null`. Copying a personal exercise
returns 409.

`DELETE /exercises/{exercise_id}` archives an owned exercise and returns 204.
Repeating the request returns 204. Archived exercises are excluded from new
selection but remain referenced by existing templates and sessions. Editing an
archived exercise returns 409. Editing or archiving a system exercise returns
403. Missing and foreign personal exercises return 404.

## Create a template

Send `POST /workout-templates`. Replace the sample UUID with an accessible ID
from `GET /exercises`:

```json
{
  "name": "Push day",
  "description": "Chest and triceps",
  "exercises": [
    {
      "exercise_id": "11111111-1111-4111-8111-111111111111",
      "position": 0,
      "notes": "Controlled tempo",
      "sets": [
        {"position": 0, "set_type": "warmup", "target_reps": 10, "target_weight_kg": "20.00"},
        {"position": 1, "set_type": "working", "target_reps": 8, "target_weight_kg": "42.50"}
      ]
    }
  ]
}
```

- Name is required, nonblank, trimmed, and limited to 120 characters.
- At least one exercise and one set per exercise are required.
- Positions are nonnegative integers, unique within each parent. Use zero-based
  positions; gaps are accepted. Responses order exercises and sets by position.
- Set type is `warmup` or `working`; target repetitions are positive integers.
- Target weight is optional/null or a nonnegative decimal with at most 8 digits
  total and 2 decimal places. Null means no external-load target.
- Description and exercise notes are optional/null strings.
- Newly selected exercises must be active system exercises or active exercises
  owned by the authenticated user.

Ownership comes from the access token. No request-body user ID is required.
Template, exercise, and set creation is one atomic transaction.

## Responses and listing

Create returns 201. Detail (`GET /workout-templates/{template_id}`) and PATCH
return 200. All three return `WorkoutTemplateRead`: `id`, `name`, nullable
`description`, `exercises`, `created_at`, and `updated_at`.

Each template exercise contains its own `id`, catalog `exercise_id`, `position`,
`notes`, the nested catalog `exercise`, and `sets`. Each set contains an `id`,
position, set type, target reps, and target weight. Decimal weights are JSON
strings such as `"42.50"`, or null. Template-exercise IDs differ from catalog IDs.

`GET /workout-templates` returns an array of complete owned templates, newest
creation time first with ID as a tie-breaker. An empty list is `[]`.
Pagination is not implemented.

## PATCH semantics

Send only changed fields to `/workout-templates/{template_id}`:

```json
{"name": "Upper body"}
```

| Field | Omitted | Explicit null | Supplied value |
| --- | --- | --- | --- |
| `name` | Keep existing | 422 | Replace validated name |
| `description` | Keep existing | Clear description | Replace description |
| `exercises` | Keep existing | 422 | Replace all exercises and sets |

An empty PATCH object is rejected. To clear the description, send:

```json
{"description": null}
```

When sending `exercises`, include every exercise and set you want to retain,
using the create input shape. Old template exercises/sets are deleted and new
rows receive new IDs. This does not edit catalog exercises. Empty exercise/set
lists are rejected. Replacement and metadata changes commit together; errors
roll back the operation.
An existing archived exercise may be retained, reordered, or removed in its
template. Its number of occurrences cannot increase. A template containing
archived exercises can still start a workout.

## DELETE and errors

`DELETE /workout-templates/{template_id}` returns 204 with no response body.
Nested template exercises/sets are deleted; catalog exercises remain.
Repeating the deletion returns 404.

| Status | Meaning |
| --- | --- |
| 401 | Missing, invalid, or expired authentication |
| 404 | Template missing or owned by someone else |
| 409 | Registration conflicts with an existing account |
| 422 | Invalid input/UUID, unknown muscle-group codes, or unavailable exercises |

Template ownership failures and missing templates both return:

```json
{"detail": "Workout template not found"}
```

Unavailable exercises produce `{"detail": "Unavailable exercises: <uuid>"}`;
multiple IDs are comma-separated. Foreign and missing exercises use the same
error. Pydantic validation instead returns an array in `detail` with field
locations and messages. Clients must handle both string and array forms.

## Workout sessions and muscle summary

Start a workout with `POST /workout-sessions` and a template ID:

```json
{"template_id": "11111111-1111-4111-8111-111111111111"}
```

The session copies the template exercises, sets, notes, and current exercise
names and muscle targets into historical snapshots. These snapshots are used
for history and summaries after later catalog edits or archiving. Exercise
selection for adding or replacing a session exercise requires an active visible
catalog exercise. An unavailable catalog ID returns 422; a missing or foreign
session or session-exercise ID returns 404.

Record an actual set with `PATCH /workout-sessions/{session_id}/sets/{set_id}`:

```json
{"actual_reps": 8, "actual_weight_kg": "42.50", "status": "completed"}
```

Complete the workout with `POST /workout-sessions/{session_id}/complete`. At
least one set must be completed. Remaining pending sets become skipped.

`GET /workout-sessions/{session_id}/muscle-summary` returns the summary of an
owned completed session. Example for three working sets targeting the upper
chest as primary and shoulders as secondary without specifying a region:

```json
{
  "session_id": "11111111-1111-4111-8111-111111111111",
  "total_working_sets": 3,
  "groups": [
    {
      "code": "chest",
      "names": {"en": "Chest", "uk": "Груди"},
      "primary_sets": 3,
      "secondary_sets": 0,
      "unspecified_primary_sets": 0,
      "unspecified_secondary_sets": 0,
      "regions": [
        {"code": "chest_upper", "names": {"en": "Upper chest", "uk": "Верх грудей"}, "primary_sets": 3, "secondary_sets": 0}
      ]
    },
    {
      "code": "shoulders",
      "names": {"en": "Shoulders", "uk": "Плечі"},
      "primary_sets": 0,
      "secondary_sets": 3,
      "unspecified_primary_sets": 0,
      "unspecified_secondary_sets": 3,
      "regions": []
    }
  ]
}
```

Only completed working sets count. A set contributes once to each root group,
with primary taking precedence over secondary within the same root. Every
selected region retains its own role. Direct root targets count toward the
corresponding `unspecified_*` subset of the root count. Groups and regions with
zero contribution are omitted. Counts and display metadata come from session
snapshots; a set may contribute to several groups.

A completed workout with only completed warm-up sets returns 200 with
`total_working_sets: 0` and `groups: []`. An owned active or cancelled session
returns 409, a foreign or missing session returns 404, and missing or invalid
authentication returns 401.

Clients can use `primary_sets + 0.25 * secondary_sets` for visualization intensity
and distinguish secondary-only participation. These counts describe the
recorded workload attributed to muscle groups.

## Manual smoke test

1. Register/login and authorize in `/docs`.
2. Read muscle groups/exercises; create a personal exercise if needed.
3. Create a template with real exercise IDs, list it, and fetch it by ID.
4. PATCH its name and verify other fields remain unchanged.
5. Clear the description, then replace the exercises with a complete list.
6. Start a session from the template, record a completed working set, and complete
   the session. Read its muscle summary.
7. Edit or archive the exercise, then verify the completed session's summary is
   identical. An archived exercise disappears from the selectable catalog.
8. Delete the template; verify 204 and then 404 on GET.

Automated tests in `tests/test_workout_template_api.py` also cover invalid
authentication, cross-user access, and rejected writes. Session API tests cover
completed workouts, historical snapshot preservation, and muscle summaries.
