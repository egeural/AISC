import json
import os
import subprocess
import time
from unittest.mock import patch
from uuid import uuid4

import pytest

from app.isolation import FIXTURE, IsolationError, command, generate


def test_reject_unexpected_output():
    with patch("app.isolation.subprocess.run") as run:
        run.return_value.stdout = b"unexpected"
        with pytest.raises(IsolationError, match="did not match"):
            generate(uuid4())


def test_timeout_targets_only_created_container():
    def timeout(args, **kwargs):
        from pathlib import Path

        Path(args[args.index("--cidfile") + 1]).write_text("a" * 64)
        raise subprocess.TimeoutExpired(args, 15)

    with patch("app.isolation.subprocess.run") as run:
        run.side_effect = [subprocess.TimeoutExpired("docker", 15)]
        with pytest.raises(IsolationError):
            generate(uuid4())
        assert run.call_count == 1
        run.side_effect = lambda args, **kw: (
            timeout(args, **kw)
            if args[1] == "run"
            else subprocess.CompletedProcess(args, 0)
        )
        with pytest.raises(IsolationError):
            generate(uuid4())
        assert run.call_args.args[0] == ["docker", "rm", "-f", "a" * 64]


@pytest.mark.skipif(os.getenv("AISC_TEST_DOCKER") != "1", reason="opt-in Docker check")
def test_live_workspace(tmp_path):
    execution_id = uuid4()
    cidfile = tmp_path / "cid"
    name = f"aisc-fixture-{execution_id}"
    # Hold stdin open while inspecting the real production launcher.
    with subprocess.Popen(
        command(execution_id, cidfile), stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        try:
            for _ in range(100):
                if cidfile.exists() and cidfile.read_text().strip():
                    break
                time.sleep(0.05)
            info = json.loads(subprocess.check_output(["docker", "inspect", name]))[0]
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
            out, _ = proc.communicate(FIXTURE.read_bytes(), timeout=10)
    assert proc.returncode == 0 and out == generate(uuid4())
    assert not subprocess.check_output(
        ["docker", "ps", "-aq", "--filter", "name=" + name]
    )
