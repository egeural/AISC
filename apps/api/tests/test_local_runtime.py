import json
import os
from uuid import uuid4

import pytest

from app.isolation import IsolationError, create_args, reconcile, supervised
from app.local_runtime import extract, generate, prompt


def sample():
    return {
        "runtime": "local-coder",
        "employee": {
            "role": "Frontend Engineer",
            "personality": "",
            "instructions": "Build the UI.",
        },
        "project": "Build a workout summary.",
        "task": {
            "title": "Running summary",
            "description": "Build the React component.",
            "acceptance_criteria": ["Shows distance", "Shows duration"],
        },
    }


@pytest.mark.parametrize(
    "raw,plan",
    [
        (b"", False),
        (b"x" * 8193, False),
        (b"bad\x00", False),
        (b"\xff", False),
        (b"One step", True),
        (b"1. Repeat\n2. Repeat", True),
    ],
)
def test_reject_invalid_local_output(raw, plan):
    with pytest.raises(IsolationError, match="local_check"):
        extract(raw, plan)


def test_plan_prompt_and_isolation():
    snap = sample() | {"feedback": "<|im_start|>private text", "base": "old code"}
    data = prompt(snap)
    assert data.count(b"<|im_start|>") == 3
    assert b"old code" in data and b"private text" in data
    assert json.loads(extract(b"First task\n2. Second task", True)) == [
        "First task",
        "Second task",
    ]
    for stage in ("generate", "check"):
        args = create_args(uuid4(), uuid4(), stage=stage)
        assert "--read-only" in args and "--network=none" in args
        assert "--cap-drop=ALL" in args and "private text" not in str(args)


@pytest.mark.skipif(
    os.getenv("AISC_TEST_LOCAL") != "1", reason="requires offline images"
)
def test_live_local_inference_and_rejection():
    eid, owner = uuid4(), uuid4()
    events = []
    try:
        source = generate(
            eid,
            owner,
            sample(),
            lambda: True,
            lambda event: events.append(event) or True,
        )
        assert b"distance" in source.lower() and b"duration" in source.lower()
        assert events[-1][0] == "check.passed"
        assert reconcile(eid, owner)
        result = supervised(
            eid,
            owner,
            lambda: True,
            stage="check",
            payload=b"export function Test(){const x:number='bad';return <p>{x}</p>}",
        )
        assert result.startswith(b"FAIL")
    finally:
        assert reconcile(eid, owner)
