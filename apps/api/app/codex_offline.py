"""Single-turn offline protocol. Never persist untrusted strings or raw diagnostics."""

import json
import os
import selectors
import time

from app.isolation import FIXTURE, MAX_BYTES, IsolationError

EXPECTED = FIXTURE.read_bytes().replace(b"__COMPONENT__", b"WorkoutSummary")
COUNTS = (120, 20, 40)


def validate_source(text):
    value = json.loads(text)
    if (
        not isinstance(value, dict)
        or set(value) != {"source"}
        or not isinstance(value["source"], str)
    ):
        raise IsolationError("invalid_output")
    data = value["source"].encode()
    if not 0 < len(data) <= MAX_BYTES or data != EXPECTED:
        raise IsolationError("invalid_output")
    return data


def lines(stream, heartbeat):
    # Bound the entire stream, including partial lines and ignored warnings.
    remaining = 65536
    buf = b""
    next_check = time.monotonic()
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        while True:
            if time.monotonic() >= next_check:
                if not heartbeat():
                    raise IsolationError("worker_lost")
                next_check = time.monotonic() + 0.5
            if not selector.select(0.5):
                continue
            data = os.read(stream.fileno(), 4096)
            if not data:
                if buf:
                    raise IsolationError("invalid_output")
                return
            remaining -= len(data)
            if remaining < 0:
                raise IsolationError("invalid_output")
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                yield line


def parse_turn(records, grant, report):
    stage = "thread.started"
    output = None
    try:
        for line in records:
            event = json.loads(line)
            kind = event["type"]
            if stage is None or not isinstance(kind, str):
                raise IsolationError("invalid_output")
            if kind in ("error", "turn.failed"):
                raise IsolationError("runtime_error")
            if kind == "item.completed":
                item = event["item"]
                # The pinned CLI warns about the deliberately synthetic model.
                if (
                    item["type"] == "error"
                    and item.get("severity") == "warning"
                    and stage == "turn.started"
                ):
                    continue
            if kind != stage:
                raise IsolationError("invalid_output")
            if stage == "thread.started":
                stage = "turn.started"
            elif stage == "turn.started":
                stage = "mock.request"
            elif stage == "mock.request":
                grant()
                stage = "item.completed"
            elif stage == "item.completed":
                if item["type"] != "agent_message":
                    raise IsolationError("invalid_output")
                output = validate_source(item["text"])
                stage = "turn.completed"
            elif stage == "turn.completed":
                usage = event["usage"]
                counts = tuple(
                    usage[k]
                    for k in ("input_tokens", "cached_input_tokens", "output_tokens")
                )
                if any(type(n) is not int for n in counts) or counts != COUNTS:
                    raise IsolationError("invalid_output")
                report(counts)
                stage = None
            else:
                raise IsolationError("invalid_output")
    except (KeyError, TypeError, ValueError, RecursionError, AttributeError):
        raise IsolationError("invalid_output") from None
    if stage is not None:
        raise IsolationError("runtime_error")
    return output


def exchange(process, snapshot, heartbeat, authorize, report):
    def send(value):
        # Large Unicode prompts can exceed the pipe capacity. Keep polling
        # the lease even if the Docker client stops consuming stdin.
        data = memoryview(json.dumps(value).encode() + b"\n")
        fd = process.stdin.fileno()
        os.set_blocking(fd, False)
        with selectors.DefaultSelector() as selector:
            selector.register(fd, selectors.EVENT_WRITE)
            while data:
                if not selector.select(0.5):
                    if not heartbeat():
                        raise IsolationError("worker_lost")
                    continue
                try:
                    data = data[os.write(fd, data) :]
                except BlockingIOError:
                    continue

    profile = snapshot["employee"]
    send(
        {
            "task": snapshot["task"],
            "profile": {
                key: profile[key]
                for key in ("name", "role", "personality", "instructions")
            },
        }
    )

    def grant():
        if not authorize():
            raise IsolationError("worker_lost")
        send({"source": EXPECTED.decode()})
        process.stdin.close()

    return parse_turn(lines(process.stdout, heartbeat), grant, report)
