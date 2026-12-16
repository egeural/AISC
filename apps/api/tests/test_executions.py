import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.worker import tick

pytestmark = pytest.mark.anyio
tasks = "/api/v1/tasks"


@pytest.fixture
async def pending(client, assignment, connection, monkeypatch):
    monkeypatch.setattr("app.worker.SCHEDULER_LOCK", -12345)
    # Shadow only the queue so a test can never claim a user's queued work.
    for table in ["executions", "execution_events", "artifacts"]:
        connection.execute(
            text(
                f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL)"
                " ON COMMIT DROP"
            )
        )
    task = (await client.post(tasks, json={**assignment, "status": "pending"})).json()
    return tasks + "/" + task["id"]


def step(connection):
    with (
        Session(connection, join_transaction_mode="create_savepoint") as db,
        db.begin(),
    ):
        db.execute(text("UPDATE pg_temp.executions SET next_step_at=now()"))
        return tick(db)


async def test_replay_history_and_progress(client, pending, assignment, connection):
    path = pending + "/executions"
    response = await client.post(path, json={"version": 1})
    assert response.status_code == 202
    first = response.json()
    assert first["status"] == "queued"
    assert (await client.post(path, json={"version": 1})).json() == first
    assert (await client.post(path, json={"version": 2})).status_code == 409
    edit = await client.patch(
        "/api/v1/employees/" + assignment["employee_id"],
        json={"version": 1, "name": "New name"},
    )
    assert edit.status_code == 200
    events = [step(connection)[1] for _ in range(4)]
    assert events == [
        "execution.started",
        "simulation.input",
        "simulation.progress",
        "execution.succeeded",
    ]
    assert step(connection) is None
    finished = (await client.get("/api/v1/executions/" + first["id"])).json()
    assert finished["employee_name"] == "Alex" and finished["status"] == "succeeded"
    assert finished["started_at"] and finished["finished_at"]
    assert [e["sequence"] for e in finished["events"]] == list(range(1, 6))
    assert "instructions" not in str(finished)
    assert (await client.post(path, json={"version": 1})).json() == finished
    second = (await client.post(path, json={"version": 2})).json()
    assert second["attempt"] == 2 and second["id"] != first["id"]
    assert second["employee_name"] == "New name"
    assert (await client.get(path)).json() == [second, finished]
    assert (await client.get(pending)).json()["status"] == "pending"


@pytest.mark.parametrize("running", [False, True])
async def test_cancel_stops_simulation(client, pending, running, connection):
    path = pending + "/executions"
    await client.post(path, json={"version": 1})
    if running:
        step(connection)
    assert (
        await client.post(pending + "/cancel", json={"version": 2})
    ).status_code == 200
    assert step(connection) is None
    run = (await client.get(path)).json()[0]
    assert run["status"] == "cancelled" and run["finished_at"]
    assert (await client.post(path, json={"version": 3})).status_code == 409


async def test_policy(client, pending, assignment, connection):
    path = pending + "/executions"
    denied = await client.post(path, json={"version": 1}, headers={"x-aisc-csrf": ""})
    assert denied.status_code == 403
    draft = (await client.post(tasks, json=assignment)).json()
    denied = await client.post(
        tasks + "/" + draft["id"] + "/executions", json={"version": 1}
    )
    assert denied.status_code == 409
    assert (await client.post(path, json={"version": 1})).status_code == 202
    await client.patch(
        "/api/v1/employees/" + assignment["employee_id"],
        json={"version": 1, "status": "disabled"},
    )
    assert step(connection)[1] == "execution.failed"
    assert (await client.post(path, json={"version": 2})).status_code == 409


async def test_fixture_content(client, pending, connection):
    from app.worker import complete

    path = pending + "/executions"
    data = {"version": 1, "runtime": "fixture-v1"}
    assert (await client.post(path, json={**data, "image": "bad"})).status_code == 422
    assert (
        await client.post(path, json={**data, "runtime": "unknown"})
    ).status_code == 422
    first = (await client.post(path, json=data)).json()
    assert first["runtime"] == "fixture-v1"
    assert (await client.post(path, json={"version": 1})).status_code == 409
    execution_id, kind = step(connection)
    assert kind == "fixture.claimed"
    with (
        Session(connection, join_transaction_mode="create_savepoint") as db,
        db.begin(),
    ):
        complete(db, execution_id, b"<script>untrusted</script>", None)
    run = (await client.get(path)).json()[0]
    assert run["status"] == "succeeded"
    assert "content" not in run["artifact"]
    content = await client.get(
        "/api/v1/artifacts/" + run["artifact"]["id"] + "/content"
    )
    assert content.headers["content-type"].startswith("text/plain")
    assert content.headers["x-content-type-options"] == "nosniff"
    assert content.text == "<script>untrusted</script>"


@pytest.mark.parametrize("scenario", ["cancel", "failure", "expired"])
async def test_no_artifact_on_failure(client, pending, connection, scenario):
    from app.worker import complete

    path = pending + "/executions"
    await client.post(path, json={"version": 1, "runtime": "fixture-v1"})
    execution_id, _ = step(connection)
    if scenario == "cancel":
        await client.post(pending + "/cancel", json={"version": 2})
    if scenario == "expired":
        assert step(connection)[1] == "execution.failed"
    with (
        Session(connection, join_transaction_mode="create_savepoint") as db,
        db.begin(),
    ):
        if scenario == "failure":
            complete(db, execution_id, None, "Fixture failed.")
        else:
            complete(db, execution_id, b"discarded", None)
    run = (await client.get(path)).json()[0]
    assert run["artifact"] is None
    assert run["status"] == ("cancelled" if scenario == "cancel" else "failed")
