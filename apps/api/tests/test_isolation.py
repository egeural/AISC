import json
import os
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.isolation import (
    FIXTURE,
    IsolationError,
    create_args,
    docker,
    owned,
    reconcile,
    supervised,
)


def test_reject_unexpected_output():
    with (
        patch("app.isolation.docker", return_value="a" * 64),
        patch("app.isolation.subprocess.Popen") as start,
    ):
        process = start.return_value.__enter__.return_value
        process.communicate.return_value = (b"unexpected", None)
        process.returncode = 0
        with pytest.raises(IsolationError, match="invalid_output"):
            supervised(uuid4(), uuid4(), lambda: True)


def test_cleanup_verifies_removal_and_refuses_ambiguous_identity():
    eid, owner = uuid4(), uuid4()
    with patch("app.isolation.docker", side_effect=["a" * 64, "", "a" * 64]) as cli:
        assert not reconcile(eid, owner)
        assert cli.call_args_list[1].args == ("rm", "-f", "a" * 64)
    with patch("app.isolation.docker", return_value="invalid") as cli:
        assert not reconcile(eid, owner)
        assert cli.call_count == 1
    with patch("app.isolation.docker", side_effect=IsolationError("docker_error")):
        assert not reconcile(eid, owner)


def test_lost_claim_before_start():
    beats = iter([True, False])
    with (
        patch("app.isolation.docker", return_value="a" * 64),
        patch("app.isolation.subprocess.Popen") as start,
    ):
        with pytest.raises(IsolationError, match="worker_lost"):
            supervised(uuid4(), uuid4(), lambda: next(beats))
        start.assert_not_called()


@pytest.mark.skipif(os.getenv("AISC_TEST_DOCKER") != "1", reason="opt-in Docker check")
def test_live_workspace():
    execution_id, owner = uuid4(), uuid4()
    cid = docker(*create_args(execution_id, owner))
    try:
        assert not owned(execution_id, uuid4())
        assert owned(execution_id, owner) == cid
        info = json.loads(docker("inspect", cid))[0]
        host = info["HostConfig"]
        assert info["Config"]["User"] == "65534:65534"
        assert host["NetworkMode"] == "none" and host["ReadonlyRootfs"]
        assert host["CapDrop"] == ["ALL"] and not host["Privileged"]
        assert any("no-new-privileges" in flag for flag in host["SecurityOpt"])
        assert not host["Binds"] and not host.get("Mounts")
        assert set(host["Tmpfs"]) == {"/workspace"}
        assert host["PidsLimit"] == 32 and host["NanoCpus"] == 500000000
        assert host["Memory"] == host["MemorySwap"] == 64 * 1024 * 1024
    finally:
        assert reconcile(execution_id, owner)
    assert not owned(execution_id, owner)
    result = supervised(execution_id, owner, lambda: True)
    assert result == FIXTURE.read_bytes().replace(b"__COMPONENT__", b"WorkoutSummary")
    assert not owned(execution_id, owner)


@pytest.mark.skipif(os.getenv("AISC_TEST_DOCKER") != "1", reason="opt-in Docker check")
def test_live_cancel_during_process(monkeypatch):
    from app import isolation

    eid, owner = uuid4(), uuid4()
    monkeypatch.setattr(isolation, "SCRIPT", "sleep 10\n" + isolation.SCRIPT)
    beats = iter([True, True, False])
    try:
        with pytest.raises(IsolationError, match="worker_lost"):
            supervised(eid, owner, lambda: next(beats))
    finally:
        assert reconcile(eid, owner)
    assert not owned(eid, owner)
