from uuid import uuid4

import pytest

pytestmark = pytest.mark.anyio
tasks = "/api/v1/tasks"
projects = "/api/v1/projects"
employees = "/api/v1/employees"


@pytest.fixture
async def assignment(client):
    employee = await client.post(
        employees,
        json={"name": "Alex", "role": "Frontend", "instructions": "Build UI."},
    )
    employee_id = employee.json()["id"]
    project = await client.post(
        projects,
        json={
            "name": "Sandbox",
            "objective": "Running log",
            "employee_ids": [employee_id],
        },
    )
    return {
        "project_id": project.json()["id"],
        "employee_id": employee_id,
        "title": " Workout summary ",
        "description": "Display the latest run.",
        "acceptance_criteria": [" Show distance ", "Show time"],
    }


async def test_lifecycle(client, assignment):
    result = await client.post(tasks, json=assignment)
    assert result.status_code == 201
    row = result.json()
    assert row["status"] == "draft" and row["eligible"]
    assert row["title"] == "Workout summary"
    assert row["acceptance_criteria"] == ["Show distance", "Show time"]
    path = tasks + "/" + row["id"]
    assert (await client.get(path)).json() == row
    listed = await client.get(tasks, params={"project_id": row["project_id"]})
    assert listed.json() == [row]
    assert (await client.get(tasks, params={"project_id": str(uuid4())})).json() == []
    edit = {**assignment, "title": "New title", "version": 1}
    edit.pop("project_id")
    assert (await client.put(path, json=edit)).json()["version"] == 2
    assert (await client.post(path + "/submit", json={"version": 1})).status_code == 409
    pending = (await client.post(path + "/submit", json={"version": 2})).json()
    assert pending["status"] == "pending" and pending["title"] == "New title"
    assert (await client.put(path, json={**edit, "version": 3})).status_code == 409
    assert (await client.post(path + "/submit", json={"version": 3})).status_code == 409
    assert (await client.post(path + "/cancel", json={"version": 3})).json()[
        "status"
    ] == "cancelled"
    for action in ["submit", "cancel"]:
        assert (
            await client.post(path + "/" + action, json={"version": 4})
        ).status_code == 409


@pytest.mark.parametrize("change", ["disabled", "archived", "removed"])
async def test_changed_team(client, assignment, change):
    row = (await client.post(tasks, json=assignment)).json()
    path = tasks + "/" + row["id"]
    if change == "removed":
        response = await client.put(
            projects + "/" + row["project_id"],
            json={
                "name": "Sandbox",
                "objective": "Log runs",
                "employee_ids": [],
                "version": 1,
            },
        )
    else:
        response = await client.patch(
            employees + "/" + row["employee_id"], json={"version": 1, "status": change}
        )
    assert response.status_code == 200
    assert (await client.post(tasks, json=assignment)).status_code == 409
    assert (await client.post(path + "/submit", json={"version": 1})).status_code == 409
    current = (await client.get(path)).json()
    assert not current["eligible"] and current["version"] == 1
    assert (await client.post(path + "/cancel", json={"version": 1})).status_code == 200


async def test_outside_project_and_validation(client, assignment):
    other = (
        await client.post(
            projects,
            json={"name": "Other", "objective": "Separate team", "employee_ids": []},
        )
    ).json()
    for change in [{"project_id": other["id"]}, {"employee_id": str(uuid4())}]:
        assert (
            await client.post(tasks, json={**assignment, **change})
        ).status_code == 409
    for change in [
        {"title": " "},
        {"description": ""},
        {"acceptance_criteria": []},
        {"acceptance_criteria": [" "]},
        {"status": "running"},
        {"status": "cancelled"},
    ]:
        assert (
            await client.post(tasks, json={**assignment, **change})
        ).status_code == 422
    denied = await client.post(tasks, json=assignment, headers={"x-aisc-csrf": ""})
    assert denied.status_code == 403
    direct = await client.post(tasks, json={**assignment, "status": "pending"})
    assert direct.status_code == 201 and direct.json()["status"] == "pending"
