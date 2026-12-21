import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.worker import WORKER, complete, tick

pytestmark = pytest.mark.anyio
tasks = "/api/v1/tasks"


@pytest.fixture
async def pending(client, assignment, connection, monkeypatch):
    monkeypatch.setattr("app.worker.SCHEDULER_LOCK", -12345)
    # Shadow only the queue so a test can never claim a user's queued work.
    for table in [
        "executions",
        "execution_events",
        "artifacts",
        "offline_usage",
        "execution_control",
        "terminal_handoffs",
    ]:
        connection.execute(
            text(
                f"CREATE TEMP TABLE {table} (LIKE public.{table} INCLUDING ALL)"
                " ON COMMIT DROP"
            )
        )
    connection.execute(
        text("INSERT INTO pg_temp.execution_control(id,paused) VALUES(1,false)")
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
    assert (await client.get(pending)).json()["latest_attempt"] == "queued"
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
        complete(
            db,
            execution_id,
            b"<script>untrusted</script>",
            None,
            removed=True,
            owner=WORKER,
        )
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

    path = pending + "/executions"
    await client.post(path, json={"version": 1, "runtime": "fixture-v1"})
    execution_id, _ = step(connection)
    if scenario == "cancel":
        await client.post(pending + "/cancel", json={"version": 2})
        assert (await client.get(pending)).json()["status"] == "cancelling"
    if scenario == "expired":
        connection.execute(text("UPDATE pg_temp.executions SET deadline_at=now()"))
        assert step(connection)[1] == "execution.stopping"
    with (
        Session(connection, join_transaction_mode="create_savepoint") as db,
        db.begin(),
    ):
        if scenario == "failure":
            complete(
                db, execution_id, None, "runtime_error", removed=True, owner=WORKER
            )
        else:
            complete(db, execution_id, b"discarded", None, removed=True, owner=WORKER)
    run = (await client.get(path)).json()[0]
    assert run["artifact"] is None
    assert (
        run["status"]
        == {"expired": "timed_out", "cancel": "cancelled", "failure": "failed"}[
            scenario
        ]
    )


def finish(connection, execution_id, removed=True, error=None, owner=WORKER):
    with (
        Session(connection, join_transaction_mode="create_savepoint") as db,
        db.begin(),
    ):
        complete(db, execution_id, b"fixture", error, removed=removed, owner=owner)


async def test_emergency_and_unconfirmed_cleanup(
    client, pending, connection, assignment
):
    path = pending + "/executions"
    switch = "/api/v1/execution-control"
    first = (
        await client.post(path, json={"version": 1, "runtime": "fixture-v1"})
    ).json()
    eid, _ = step(connection)
    second = (await client.post(tasks, json={**assignment, "status": "pending"})).json()
    other = tasks + "/" + second["id"] + "/executions"
    await client.post(other, json={"version": 1})
    assert (
        await client.post(switch + "/stop", headers={"x-aisc-csrf": ""})
    ).status_code == 403
    assert (await client.post(switch + "/stop")).json()["stopping"] == 1
    assert (await client.get(other)).json()[0]["status"] == "cancelled"
    assert (await client.post(other, json={"version": 2})).status_code == 409
    finish(connection, eid, False)
    assert (await client.post(switch + "/resume")).status_code == 409
    row = (await client.get("/api/v1/executions/" + first["id"])).json()
    assert row["status"] == "stopping" and row["finished_at"] is None
    assert row["events"][-1]["kind"] == "cleanup.pending"
    finish(connection, eid)
    assert (await client.get(path)).json()[0]["status"] == "cancelled"
    assert (await client.get(switch)).json()["paused"]
    assert not (await client.post(switch + "/resume")).json()["paused"]
    assert (await client.post(other, json={"version": 2})).status_code == 202


async def test_lost_worker_and_bounded_retries(client, pending, connection):
    from uuid import uuid4

    path = pending + "/executions"
    for version in range(1, 4):
        data = {"runtime": "fixture-v1", "version": version}
        response = await client.post(path, json=data)
        assert response.status_code == 202
        eid, _ = step(connection)
        finish(connection, eid, owner=uuid4())
        assert (await client.get(path)).json()[0]["status"] == "running"
        connection.execute(
            text("UPDATE pg_temp.executions SET heartbeat_at=now()-interval '12s'")
        )
        assert step(connection)[1] == "execution.stopping"
        finish(connection, eid)
        row = (await client.get(path)).json()[0]
        assert row["status"] == "interrupted" and row["artifact"] is None
        assert row["failure_code"] == "worker_lost"
        assert row["can_retry"] == (version < 3)
        assert row["retry_count"] == version - 1
        assert (await client.post(path, json=data)).json()["id"] == row["id"]
    assert (await client.post(path, json={**data, "version": 4})).status_code == 409
    assert len((await client.get(path)).json()) == 3


@pytest.mark.parametrize("running", [True, False])
async def test_stop_attempt_preserves_task(client, pending, connection, running):
    path = pending + "/executions"
    row = (await client.post(path, json={"version": 1})).json()
    if running:
        step(connection)
    url = "/api/v1/executions/" + row["id"] + "/cancel"
    for _ in range(2):
        assert (await client.post(url)).json()["status"] == "cancelled"
    assert (await client.get(pending)).json()["status"] == "pending"
    assert step(connection) is None


async def test_offline_reservation(client, pending, assignment):
    path = pending + "/executions"
    employee = "/api/v1/employees/" + assignment["employee_id"]
    data = {"version": 1, "runtime": "codex-offline-v1"}
    assert (await client.get(employee)).json()["offline_token_limit"] == 0
    assert (await client.post(path, json=data)).status_code == 409
    assert (
        await client.post(path, json={**data, "runtime": "live"})
    ).status_code == 422
    assert (
        await client.post(path, json={**data, "endpoint": "external"})
    ).status_code == 422
    await client.patch(employee, json={"version": 1, "offline_token_limit": 160})
    row = (await client.post(path, json=data)).json()
    assert row["usage"]["state"] == "reserved"
    assert (await client.post(path, json=data)).json() == row
    other = (await client.post(tasks, json={**assignment, "status": "pending"})).json()
    second = tasks + "/" + other["id"] + "/executions"
    assert (await client.post(second, json=data)).status_code == 409
    cancel = await client.post("/api/v1/executions/" + row["id"] + "/cancel")
    assert cancel.json()["usage"]["state"] == "released"
    assert (await client.post(second, json=data)).status_code == 202


@pytest.mark.parametrize(
    "scenario", ["lost", "deadline", "cancel", "emergency", "limit"]
)
async def test_offline_revocation(
    client, pending, connection, assignment, monkeypatch, scenario
):
    from app.worker import heartbeat

    monkeypatch.setattr("app.worker.engine", connection)
    path = pending + "/executions"
    employee = "/api/v1/employees/" + assignment["employee_id"]
    await client.patch(employee, json={"version": 1, "offline_token_limit": 160})
    data = {"version": 1, "runtime": "codex-offline-v1"}
    assert (await client.post(path, json=data)).status_code == 202
    eid, kind = step(connection)
    assert kind == "codex.claimed"
    if scenario != "limit":
        assert heartbeat(eid, grant=True)
        assert not heartbeat(eid, grant=True)
    if scenario == "lost":
        connection.execute(
            text("UPDATE pg_temp.executions SET heartbeat_at=now()-interval '12s'")
        )
        step(connection)
    elif scenario == "deadline":
        connection.execute(
            text("UPDATE pg_temp.executions SET deadline_at=now()-interval '1s'")
        )
    elif scenario == "limit":
        await client.patch(employee, json={"version": 2, "offline_token_limit": 0})
    elif scenario == "cancel":
        await client.post(f"/api/v1/executions/{eid}/cancel")
    else:
        await client.post("/api/v1/execution-control/stop")
    assert not heartbeat(eid, grant=True)
    assert not heartbeat(eid, counts=(120, 20, 40))
    finish(connection, eid)
    row = (await client.get(path)).json()[0]
    assert row["usage"]["state"] == ("released" if scenario == "limit" else "unknown")
    assert row["usage"]["input_tokens"] is None and not row["artifact"]
    assert row["status"] == {
        "lost": "interrupted",
        "deadline": "timed_out",
        "limit": "failed",
    }.get(scenario, "cancelled")


async def test_local_review_and_limit(client, pending, connection, assignment):
    path = pending + "/executions"
    settings = "/api/v1/workspace"
    data = {"runtime": "local-coder", "version": 1}
    assert (
        await client.put(settings, json={"daily_limit": 1, "previous": 30})
    ).status_code == 200
    assert (
        await client.put(settings, json={"daily_limit": 0, "previous": 30})
    ).status_code == 409
    assert (await client.post(path, json=data)).status_code == 202
    eid, kind = step(connection)
    assert kind == "local.claimed"
    finish(connection, eid)
    state = (await client.get(settings)).json()
    assert state["reviews"] == 1 and state["today"] == 1
    assert (await client.post(path, json={**data, "version": 2})).status_code == 409
    url = f"/api/v1/executions/{eid}/review"
    assert (
        await client.post(url, json={"decision": "accept", "checks": [0]})
    ).status_code == 422
    assert (await client.post(url, json={"decision": "revise"})).status_code == 422
    assert (
        await client.post(url, json={"decision": "revise", "note": "Add title"})
    ).status_code == 200
    assert (
        await client.post(url, json={"decision": "accept", "checks": [0, 1]})
    ).status_code == 409
    assert (await client.post(path, json={**data, "version": 3})).status_code == 409
    await client.put(settings, json={"daily_limit": 2, "previous": 1})
    assert (await client.post(path, json={**data, "version": 3})).status_code == 202
    eid, _ = step(connection)
    snap = connection.scalar(
        text("SELECT snapshot FROM pg_temp.executions WHERE attempt=2")
    )
    assert snap["feedback"] == "Add title"
    finish(connection, eid)
    url = f"/api/v1/executions/{eid}"
    assert (await client.get(url + "/patch")).status_code == 200
    ok = {"decision": "accept", "checks": [0, 1]}
    assert (
        await client.post(url + "/review", json=ok, headers={"x-aisc-csrf": ""})
    ).status_code == 403
    assert (await client.post(url + "/review", json=ok)).status_code == 200
    assert (await client.get(pending)).json()["status"] == "completed"
    assert (await client.post(path, json={**data, "version": 5})).status_code == 409


async def test_local_assignment_and_handoff(client, pending, connection, assignment):
    from uuid import uuid4

    path = pending + "/executions"
    data = {"version": 1, "runtime": "local-plan"}
    assert (await client.post(path, json=data)).status_code == 202
    eid, _ = step(connection)
    with (
        Session(connection, join_transaction_mode="create_savepoint") as db,
        db.begin(),
    ):
        complete(
            db, eid, b'["First step","Second step"]', None, removed=True, owner=WORKER
        )
    url = f"/api/v1/executions/{eid}/review"
    alex = assignment["employee_id"]
    accept = {"decision": "accept", "checks": [0, 1]}
    assert (
        await client.post(url, json={**accept, "assignments": [alex, str(uuid4())]})
    ).status_code == 409
    assert (
        await client.post(url, json={**accept, "assignments": [alex, alex]})
    ).status_code == 200
    assert (await client.get(pending)).json()["status"] == "planned"
    rows = (
        await client.get(tasks, params={"project_id": assignment["project_id"]})
    ).json()
    assert len(rows) == 3
    first = next(t for t in rows if t["title"] == "First step")
    second = next(t for t in rows if t["depends_on"] == first["id"])
    data["runtime"] = "local-coder"
    blocked = tasks + "/" + second["id"] + "/executions"
    assert (await client.post(blocked, json=data)).status_code == 409
    assert (
        await client.post(tasks + "/" + first["id"] + "/executions", json=data)
    ).status_code == 202
    eid, _ = step(connection)
    finish(connection, eid)
    assert (
        await client.post(
            f"/api/v1/executions/{eid}/review",
            json={"decision": "accept", "checks": [0]},
        )
    ).status_code == 200
    assert (await client.post(blocked, json=data)).status_code == 202
    await client.patch(
        "/api/v1/employees/" + alex, json={"version": 1, "local_enabled": False}
    )
    assert step(connection)[1] == "execution.failed"
    assert (await client.get(blocked)).json()[0]["failure_code"] == "local_disabled"


@pytest.mark.parametrize("stale", [True, False])
async def test_project_review(client, pending, assignment, connection, stale):
    project = "/api/v1/projects/" + assignment["project_id"] + "/files"
    post = {
        "files": {"src/main.py": "print(1)\n", "README.md": "Example"},
        "revision": 0,
    }
    assert (
        await client.put(project, json=post, headers={"x-aisc-csrf": ""})
    ).status_code == 403
    assert (
        await client.put(project, json={**post, "files": {"../../bad.py": "1"}})
    ).status_code == 422
    result = await client.put(project, json=post)
    assert result.status_code == 200 and "print(1)" not in result.text
    assert (await client.put(project, json=post)).status_code == 409
    params = {
        "version": 1,
        "runtime": "local-project",
        "revision": 1,
        "targets": ["src/main.py", "new.js"],
    }
    path = pending + "/executions"
    assert (
        await client.post(path, json={**params, "targets": ["../x.js"]})
    ).status_code == 409
    assert (await client.post(path, json=params)).status_code == 202
    assert (
        await client.post(path, json={**params, "targets": ["other.ts"]})
    ).status_code == 409
    eid, _ = step(connection)
    with (
        Session(connection, join_transaction_mode="create_savepoint") as db,
        db.begin(),
    ):
        complete(
            db,
            eid,
            b'{"src/main.py":"print(2)","new.js":"const x=2"}',
            None,
            removed=True,
            owner=WORKER,
        )
    assert not (await client.get(project + "/patch")).text
    url = f"/api/v1/executions/{eid}"
    diff = (await client.get(url + "/patch")).text
    assert "print(2)" in diff and "b/new.js" in diff
    if stale:
        await client.put(project, json={**post, "revision": 1})
    approval = await client.post(
        url + "/review", json={"decision": "accept", "checks": [0, 1]}
    )
    assert approval.status_code == (409 if stale else 200)
    assert (await client.get(project + "/patch")).text == ("" if stale else diff)


async def test_terminal_requires_matching_task_and_confirmation(
    client, pending, connection, monkeypatch
):
    import hashlib
    from unittest.mock import Mock
    from uuid import UUID

    from app import terminal
    from app.employees import Employee
    from app.projects import Project
    from app.tasks import Task

    with Session(connection, join_transaction_mode="create_savepoint") as db:
        task = db.get(Task, UUID(pending.split("/")[-1]))
        prompt = terminal.build_prompt(
            db.get(Project, task.project_id),
            db.get(Employee, task.employee_id),
            task,
            [],
        )
    launch = Mock()
    monkeypatch.setattr(terminal, "launch", launch)
    url = pending + "/terminal"
    data = {
        "version": 1,
        "targets": [],
        "digest": hashlib.sha256(prompt.encode()).hexdigest(),
        "provider": "Codex",
    }
    assert (
        await client.post(url, json=data, headers={"x-aisc-csrf": ""})
    ).status_code == 403
    for field, value in [("provider", "sh"), ("path", "/tmp"), ("prompt", "fake")]:
        assert (await client.post(url, json=data | {field: value})).status_code == 422
    for field, value in [("version", 2), ("targets", ["../etc"]), ("digest", "0" * 64)]:
        assert (await client.post(url, json=data | {field: value})).status_code == 409
    launch.assert_not_called()
    response = await client.post(url, json=data)
    assert response.status_code == 202 and "Build UI" not in response.text
    assert launch.call_args.args[2]["prompt"] == prompt
    rows = (await client.get(url)).json()
    assert len(rows) == 1 and rows[0]["status"] == "waiting"
    assert (await client.get(pending)).json()["has_terminal"]
    assert "prompt" not in rows[0] and "digest" not in rows[0]
    connection.execute(
        text(
            "UPDATE pg_temp.terminal_handoffs SET created_at=now()-interval '6 minutes'"
        )
    )
    assert (await client.get(url)).json()[0]["status"] == "expired"
    await client.post("/api/v1/execution-control/stop")
    assert (await client.post(url, json=data)).status_code == 409
    launch.assert_called_once()


@pytest.mark.parametrize("decision", ["completed", "revise"])
async def test_review_terminal(client, pending, connection, decision):
    from uuid import UUID

    from app.terminal import Handoff

    with (
        Session(connection, join_transaction_mode="create_savepoint") as db,
        db.begin(),
    ):
        row = Handoff(
            task_id=UUID(pending.split("/")[-1]),
            task_version=1,
            provider="Claude Code",
            employee="Alex",
        )
        db.add(row)
        db.flush()
        url = pending + "/terminal"
        review = f"{url}/{row.id}/review"

    data = {
        "decision": decision,
        "checks": [0, 1],
        "note": "Checked output in both files.",
    }
    assert (await client.post(review, json=data)).status_code == 409
    connection.execute(text("UPDATE pg_temp.terminal_handoffs SET status='approved'"))
    summary = (await client.get("/api/v1/workspace")).json()
    assert summary["reviews"] == 1
    assert any(
        item["status"] == "review" and item["runtime"] == "Claude Code · Terminal"
        for item in summary["activity"]
    )
    assert (
        await client.post(review, json=data, headers={"x-aisc-csrf": ""})
    ).status_code == 403
    for note in ["   ", "sk-" + "x" * 16]:
        assert (
            await client.post(review, json=data | {"note": note})
        ).status_code == 422
    for checks in [[0], [0, 0], [1, 2]]:
        partial = data | {"decision": "completed", "checks": checks}
        assert (await client.post(review, json=partial)).status_code == 409
    assert (await client.post(review, json=data)).status_code == 200
    assert (await client.post(review, json=data)).status_code == 409
    result = (await client.get(url)).json()[0]
    assert result["status"] == decision and result["note"] == data["note"]
    assert (await client.get("/api/v1/workspace")).json()["reviews"] == 0
    project = (await client.get(pending)).json()["project_id"]
    entries = (await client.get(f"/api/v1/projects/{project}/activity")).json()
    assert entries[0]["status"] == decision and entries[0]["file"] is None
    task = connection.execute(
        text("SELECT status, version FROM tasks WHERE id=:id"),
        {"id": pending.split("/")[-1]},
    ).one()
    assert task == ("completed" if decision == "completed" else "pending", 2)
    assert (await client.get(pending + "/executions")).json() == []


@pytest.mark.parametrize("provider", ["Claude Code", "Codex"])
async def test_read_only_inspection(
    client, connection, pending, monkeypatch, tmp_path, provider
):
    from app import inspection_source, inspections

    file = tmp_path / "game.js"
    file.write_text("const lives=3")
    (tmp_path / "other.js").write_text("unselected")
    monkeypatch.setattr(inspection_source, "choose", lambda: tmp_path)
    monkeypatch.setattr(inspections, "engine", connection)
    monkeypatch.setitem(inspections.BINARIES, provider, "/usr/bin/false")
    sent = []

    def run(name, prompt, pulse):
        assert name == provider
        sent.append(prompt)
        assert "const lives=3" in prompt and "unselected" not in prompt
        assert pulse([("inspection.started", "Starting.")])
        file.write_text("const lives=2")
        (tmp_path / "other.js").unlink()
        (tmp_path / "new.md").write_text("extra")
        return "Check the third collision."

    monkeypatch.setattr(inspections.inspection_cli, "invoke", run)
    path = pending + "/inspection/"
    assert (
        await client.post(
            pending + "/executions", json={"runtime": "inspect-codex", "version": 1}
        )
    ).status_code == 422
    assert (
        await client.post(path + "folder", json={"version": 1, "path": "/"})
    ).status_code == 422
    chosen = (await client.post(path + "folder", json={"version": 1})).json()
    data = {
        "token": chosen["token"],
        "paths": ["game.js"],
        "provider": provider,
        "version": 1,
    }
    preview = (await client.post(path + "preview", json=data)).json()
    assert not sent
    assert (
        await client.post(path + "send", json=data | {"digest": preview["digest"]})
    ).status_code == 422
    data |= {"digest": preview["digest"], "confirm": "SEND"}
    assert (
        await client.post(path + "send", json=data, headers={"x-aisc-csrf": ""})
    ).status_code == 403
    file.write_text("changed")
    assert (await client.post(path + "send", json=data)).status_code == 409
    file.write_text("const lives=3")
    assert (
        await client.post(path + "send", json=data | {"paths": ["other.js"]})
    ).status_code == 409
    assert not sent
    result = await client.post(path + "send", json=data)
    assert result.status_code == 202, result.text
    assert sent == [preview["prompt"]]
    assert (await client.post(path + "send", json=data)).status_code == 409
    row = (await client.get(pending + "/executions")).json()[0]
    assert row["status"] == "succeeded"
    assert row["artifact"]["filename"] == "Report.json"
    report = (
        await client.get("/api/v1/artifacts/" + row["artifact"]["id"] + "/content")
    ).json()
    assert report["answer"] == "Check the third collision."
    assert "lives=2" in report["patch"]
    assert [item["kind"] for item in report["changes"]] == [
        "modified",
        "added",
        "removed",
    ]
    assert "unselected" not in str(report)
    assert (await client.get("/api/v1/workspace")).json()["reviews"] == 1
    assert (
        await client.post(pending + "/executions", json={"version": 2})
    ).status_code == 409
    decision = {"decision": "accept", "checks": [0, 1]}
    review = await client.post(
        "/api/v1/executions/" + row["id"] + "/review", json=decision
    )
    assert review.status_code == 200
    assert (await client.get(pending)).json()["status"] == "completed"


@pytest.mark.parametrize("reason", ["emergency", "lost", "failed"])
async def test_inspection_interruption(
    client, connection, pending, monkeypatch, tmp_path, reason
):
    import subprocess

    from app import inspection_source, inspections

    (tmp_path / "game.js").write_text("const game = 1")
    monkeypatch.setattr(inspection_source, "choose", lambda: tmp_path)
    monkeypatch.setattr(inspections, "engine", connection)
    monkeypatch.setitem(inspections.BINARIES, "Codex", "/usr/bin/false")

    def interrupt(provider, prompt, pulse):
        if reason == "failed":
            raise subprocess.SubprocessError("private diagnostic")
        if reason == "emergency":
            connection.execute(text("UPDATE pg_temp.execution_control SET paused=true"))
        else:
            connection.execute(
                text("UPDATE pg_temp.executions SET heartbeat_at=now()-interval '30 s'")
            )
        step(connection)
        assert not pulse([])
        raise InterruptedError

    monkeypatch.setattr(inspections.inspection_cli, "invoke", interrupt)
    path = pending + "/inspection/"
    chosen = (await client.post(path + "folder", json={"version": 1})).json()
    data = {
        "token": chosen["token"],
        "paths": ["game.js"],
        "provider": "Codex",
        "version": 1,
    }
    preview = (await client.post(path + "preview", json=data)).json()
    response = await client.post(
        path + "send", json=data | {"digest": preview["digest"], "confirm": "SEND"}
    )
    assert response.status_code == 202
    row = (await client.get(pending + "/executions")).json()[0]
    assert (
        row["status"]
        == {"emergency": "cancelled", "lost": "interrupted", "failed": "failed"}[reason]
    )
    assert row["artifact"] is None and "private diagnostic" not in str(row)
    assert (await client.get("/api/v1/workspace")).json()["reviews"] == 0
