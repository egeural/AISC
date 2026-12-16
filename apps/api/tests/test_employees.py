from uuid import uuid4

import pytest

pytestmark = pytest.mark.anyio
url = "/api/v1/employees"
profile = {
    "name": " Alex ",
    "role": "UI engineer",
    "personality": "Precise",
    "instructions": "Build accessible components.",
}


async def test_lifecycle(client):
    result = await client.post(url, json=profile)
    assert result.status_code == 201
    row = result.json()
    assert (row["name"], row["status"], row["version"]) == ("Alex", "active", 1)
    path = f"{url}/{row['id']}"
    assert (await client.get(path)).json() == row
    edited = await client.patch(path, json={"version": 1, "role": "Design lead"})
    assert edited.json()["role"] == "Design lead"
    assert edited.json()["instructions"] == profile["instructions"]
    stale = await client.patch(path, json={"version": 1, "status": "disabled"})
    assert stale.status_code == 409
    for version, status in enumerate(["disabled", "active", "archived"], start=2):
        response = await client.patch(path, json={"version": version, "status": status})
        assert response.json()["status"] == status
        assert response.json()["version"] == version + 1
    for change in [{"role": "QA"}, {"status": "active"}]:
        denied = await client.patch(path, json={"version": 5, **change})
        assert denied.status_code == 409
    assert response.json() in (await client.get(url)).json()
    assert (await client.delete(path)).status_code == 405


async def test_validation(client):
    for invalid in [
        {"role": "  "},
        {"instructions": ""},
        {"name": "a" * 101},
        {"name": "\x00"},
        {"status": "active"},
        {"personality": "x" * 2001},
    ]:
        assert (await client.post(url, json={**profile, **invalid})).status_code == 422
    path = f"{url}/{uuid4()}"
    for patch in [
        {},
        {"name": None},
        {"status": "active", "role": "QA"},
        {"status": "bad"},
        {"version": True},
        {"permissions": {}},
    ]:
        result = await client.patch(path, json={"version": 1, **patch})
        assert result.status_code == 422
    assert (await client.get(path)).status_code == 404
    result = await client.patch(path, json={"version": 1, "name": "Lee"})
    assert result.status_code == 404


async def test_write_guard(client):
    for headers in [{"origin": "https://other.test"}, {"x-aisc-csrf": ""}]:
        response = await client.post(url, json=profile, headers=headers)
        assert response.status_code == 403
        response = await client.patch(
            f"{url}/{uuid4()}", json={"version": 1, "name": "Lee"}, headers=headers
        )
        assert response.status_code == 403
