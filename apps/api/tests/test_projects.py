from uuid import uuid4

import pytest

pytestmark = pytest.mark.anyio
projects = "/api/v1/projects"
employees = "/api/v1/employees"


async def hire(client, name):
    response = await client.post(
        employees,
        json={"name": name, "role": "Engineer", "instructions": "Build the UI."},
    )
    return response.json()["id"]


def team(*ids):
    return {
        "name": " Sandbox ",
        "objective": "Build a training log.",
        "employee_ids": ids,
    }


async def test_shared_members_and_stale_edit(client):
    alex = await hire(client, "Alex")
    lee = await hire(client, "Lee")
    first = await client.post(projects, json=team(alex, lee))
    assert first.status_code == 201
    row = first.json()
    assert row["name"] == "Sandbox"
    assert {m["id"] for m in row["members"]} == {alex, lee}
    assert "instructions" not in row["members"][0]
    second = (await client.post(projects, json={**team(alex), "name": "Second"})).json()
    path = projects + "/" + row["id"]
    edit = {**team(lee), "version": 1, "objective": "Revised"}
    changed = (await client.put(path, json=edit)).json()
    assert changed["version"] == 2 and changed["objective"] == "Revised"
    assert [m["id"] for m in changed["members"]] == [lee]
    assert (await client.put(path, json=edit)).status_code == 409
    assert (await client.get(path)).json() == changed
    assert second in (await client.get(projects)).json()


@pytest.mark.parametrize("status", ["disabled", "archived"])
async def test_eligibility_and_atomicity(client, status):
    alex = await hire(client, "Alex")
    row = (await client.post(projects, json=team(alex))).json()
    path = projects + "/" + row["id"]
    await client.patch(employees + "/" + alex, json={"version": 1, "status": status})
    assert (await client.post(projects, json=team(alex))).status_code == 409
    retained = await client.put(path, json={**team(alex), "version": 1})
    assert retained.json()["members"][0]["status"] == status
    removed = await client.put(path, json={**team(), "version": 2})
    assert removed.json()["members"] == []
    bad = {**team(alex), "version": 3, "objective": "Invalid"}
    assert (await client.put(path, json=bad)).status_code == 409
    assert (await client.get(path)).json() == removed.json()


async def test_validation_and_write_guard(client):
    alex = await hire(client, "Alex")
    for data in [
        team(alex, alex),
        {**team(), "name": " "},
        {**team(), "objective": ""},
        {**team(), "workspace_ref": "/tmp"},
    ]:
        assert (await client.post(projects, json=data)).status_code == 422
    assert (await client.post(projects, json=team(str(uuid4())))).status_code == 409
    assert (await client.get(projects + "/" + str(uuid4()))).status_code == 404
    for headers in [{"origin": "https://other.test"}, {"x-aisc-csrf": ""}]:
        denied = await client.post(projects, json=team(), headers=headers)
        assert denied.status_code == 403
