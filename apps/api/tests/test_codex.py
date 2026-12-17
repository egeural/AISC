import json
import os
from uuid import uuid4

import pytest

from app.codex_offline import COUNTS, EXPECTED, exchange, lines, parse_turn
from app.isolation import (
    IsolationError,
    docker,
    owned,
    reconcile,
    supervised,
)

SAMPLE = EXPECTED.decode()


def transcript(source=SAMPLE):
    return [
        json.dumps(record)
        for record in [
            {"type": "thread.started"},
            {"type": "turn.started"},
            {"type": "mock.request"},
            {
                "type": "item.completed",
                "item": {
                    "type": "agent_message",
                    "text": json.dumps({"source": source}),
                },
            },
            {
                "type": "turn.completed",
                "usage": {
                    "input_tokens": 120,
                    "cached_input_tokens": 20,
                    "output_tokens": 40,
                },
            },
        ]
    ]


def test_single_turn():
    events = []
    assert (
        parse_turn(transcript(), lambda: events.append("grant"), events.append)
        == EXPECTED
    )
    assert events == ["grant", COUNTS]


@pytest.mark.parametrize(
    "records",
    [
        transcript("x" * 8193),
        transcript("private-canary"),
        transcript() + ['{"type":null}'],
        transcript()[:-1],
        transcript()[:3] + transcript()[2:],
        transcript()[:-1] + ['{"type":"turn.completed","usage":{}}'],
        transcript() + ['{"type":"unexpected"}'],
        ['{"type":"turn.failed","error":"private-canary"}'],
        ['{"type":"item.completed","item":{"type":"reasoning"}}'],
        ["{"],
        ["null"],
        [b"\xff"],
    ],
)
def test_fail_closed(records):
    with pytest.raises(IsolationError) as err:
        parse_turn(records, lambda: None, lambda _: None)
    assert str(err.value) in ("invalid_output", "runtime_error")


def test_bounded_partial_stream(tmp_path):
    path = tmp_path / "stream"
    path.write_bytes(b"x" * 65537)
    with (
        path.open("rb") as stream,
        pytest.raises(IsolationError, match="invalid_output"),
    ):
        list(lines(stream, lambda: True))


@pytest.mark.skipif(os.getenv("AISC_TEST_DOCKER") != "1", reason="opt-in Docker check")
@pytest.mark.parametrize("allow", [True, False])
def test_live_offline_cli(monkeypatch, allow):
    eid, owner = uuid4(), uuid4()
    monkeypatch.setenv("AISC_SYNTHETIC_CANARY", "host-only-canary")
    snapshot = {
        "task": {"title": "Test & $(exit 1)"},
        "employee": dict.fromkeys(
            ["name", "role", "personality", "instructions"], "Test"
        ),
    }
    reports = []

    def authorize():
        cid = owned(eid, owner)
        info = json.loads(docker("inspect", cid))[0]
        host = info["HostConfig"]
        assert host["NetworkMode"] == "none" and host["ReadonlyRootfs"]
        assert not host["Privileged"] and not host["Binds"] and not host.get("Mounts")
        assert "host-only-canary" not in str(info)
        assert "Test &" not in str(info)
        assert "65534:65534" == info["Config"]["User"]
        assert host["CapDrop"] == ["ALL"]
        # Check all readable live process environments, returning only a boolean.
        assert (
            docker(
                "exec",
                cid,
                "sh",
                "-c",
                'if grep -qE "AISC_SYNTHETIC_CANARY|OPENAI_API_KEY|CODEX_API_KEY" '
                "/proc/[0-9]*/environ 2>/dev/null; "
                "then echo exposed; else echo clean; fi",
            )
            == "clean"
        )
        reports.append("request")
        return allow

    def adapter(process):
        return exchange(process, snapshot, lambda: True, authorize, reports.append)

    try:
        if allow:
            assert supervised(eid, owner, lambda: True, adapter) == EXPECTED
            assert reports == ["request", COUNTS]
        else:
            with pytest.raises(IsolationError, match="worker_lost"):
                supervised(eid, owner, lambda: True, adapter)
            assert reports == ["request"]
    finally:
        assert reconcile(eid, owner)
    assert not owned(eid, owner)
