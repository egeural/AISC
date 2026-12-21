import json
import os
import socket
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import Mock

import pytest

from app import terminal, terminal_client
from app.executions import Conflict


@pytest.mark.parametrize("provider", ["Codex", "Claude Code"])
@pytest.mark.parametrize("decision", ["SEND", "", "send"])
def test_native_approval(tmp_path, monkeypatch, provider, decision):
    folder = tmp_path / "A project; $(echo hidden)"
    folder.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(terminal_client, "choose", lambda: folder)
    monkeypatch.setattr("builtins.input", lambda _: decision)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "private-canary")
    monkeypatch.setattr(os, "access", lambda *_: True)
    execute = Mock()
    monkeypatch.setattr(os, "execve", execute)
    prompt = "Project: sandbox\n$HOME; $(touch file)\n' -p --no-confirm"
    client, server = socket.socketpair()
    with client, server:
        data = {
            "provider": provider,
            "project": "Sample",
            "employee": "Alex",
            "prompt": prompt,
        }
        server.sendall(json.dumps(data).encode() + b"\nOK\n")
        terminal_client.session(client)
        if decision != "SEND":
            execute.assert_not_called()
            return
        assert server.recv(5) == b"SEND\n"
        binary, args, env = execute.call_args.args
        assert binary == terminal.BINARIES[provider]
        assert args[-2:] == ["--", prompt]
        assert ("plan" if provider == "Claude Code" else "read-only") in args
        assert env["PWD"] == str(folder)
        assert "private-canary" not in str(env)
        assert not (folder / "file").exists()


@pytest.mark.parametrize("reason", ["pause", "expired", "changed", "approved"])
def test_one_time_channel(monkeypatch, reason):
    from contextlib import nullcontext

    preview = {"prompt": "test", "versions": [1, 1]}

    def verify(*_):
        if reason == "pause":
            raise Conflict()
        return preview if reason != "changed" else preview | {"versions": [1, 2]}

    monkeypatch.setattr(terminal, "verify", verify)
    session = Mock()
    session.get.return_value.status = "waiting"
    session.begin.return_value = nullcontext()
    monkeypatch.setattr(terminal, "Session", lambda _: nullcontext(session))
    monkeypatch.setattr(terminal, "slot", threading.BoundedSemaphore())
    assert terminal.slot.acquire(False)
    folder = tempfile.TemporaryDirectory(dir="/tmp")
    path = Path(folder.name) / "request"
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(path))
    listener.listen()
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(3)
        client.connect(str(path))
        client.sendall(b"SEND\n")
        deadline = time.monotonic() + (-1 if reason == "expired" else 3)
        terminal.serve(listener, folder, None, None, preview, deadline, None)
        with client.makefile("rb") as stream:
            assert json.loads(stream.readline()) == preview
            assert stream.readline() == (b"OK\n" if reason == "approved" else b"")
    assert not path.exists() and terminal.slot.acquire(False)
