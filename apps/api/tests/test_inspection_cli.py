import os
import subprocess
import sys
import time
from uuid import uuid4

import pytest

from app import inspection_cli as cli
from app import inspection_source as source


def test_folder_boundaries_and_expiry(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    (root / "src").mkdir()
    (root / "src/main.js").write_text("1")
    (root / ".env").write_text("ignored")
    (root / "keys.js").write_text("password = 'example-secret'")
    (tmp_path / "external.js").write_text("outside")
    (root / "link.js").symlink_to(tmp_path / "external.js")
    (root / "tree").symlink_to(tmp_path)
    os.link(tmp_path / "external.js", root / "hard.js")
    os.mkfifo(root / "fifo.js")
    monkeypatch.setattr(source, "choose", lambda: root)
    tid = uuid4()
    selection = source.select_folder(tid)
    assert selection["files"] == [{"path": "src/main.js", "bytes": 1}]
    token = selection["token"]
    with pytest.raises(ValueError):
        source.lookup(uuid4(), token)
    folder = source.lookup(tid, token)
    before = source.scan(folder).files
    (root / "src/main.js").write_text("2")
    (root / "hello.md").write_text("hi")
    assert source.changes(before, source.scan(folder).files) == [
        {"kind": "added", "path": "hello.md"},
        {"kind": "modified", "path": "src/main.js"},
    ]
    root.rename(tmp_path / "old")
    root.mkdir()
    with pytest.raises(ValueError):
        source.scan(folder)
    monkeypatch.setattr(time, "monotonic", lambda: folder.expires + 1)
    with pytest.raises(ValueError):
        source.lookup(tid, token)


@pytest.mark.parametrize("provider", ["Codex", "Claude Code"])
def test_cli_only_final_text(provider, monkeypatch):
    args = cli.command(provider)
    assert "--json" in args or "stream-json" in args
    assert "read-only" in args or "--restricted" in args
    monkeypatch.setenv("OPENAI_API_KEY", "do-not-forward")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "do-not-forward")
    program = """
import json,os,sys
assert not os.listdir('.')
assert not any('API_KEY' in name for name in os.environ)
assert sys.stdin.read()=='x'*90000
def send(**data):print(json.dumps(data),flush=True)
send(type="system",subtype="init",secret="not shown")
send(type="assistant",message={"text":"private"})
send(type="item.completed",item={"type":"agent_message","text":"ok"})
send(type="turn.completed")
send(type="result",subtype="success",result="ok")
"""
    monkeypatch.setattr(cli, "command", lambda _: [sys.executable, "-I", "-c", program])
    events = []
    assert (
        cli.invoke(provider, "x" * 90000, lambda batch: events.extend(batch) or True)
        == "ok"
    )
    assert events and "private" not in str(events) and "not shown" not in str(events)


@pytest.mark.parametrize(
    "line",
    [
        b'{"type":"result","subtype":"success","result":"Bearer fake-credential"}',
        b'{"type":"result","subtype":"error","is_error":true}',
        b'{"type":"assistant"}',
        b"invalid",
    ],
)
def test_reject_unsafe_and_incomplete(line):
    protocol = cli.Protocol("Claude Code")
    with pytest.raises((ValueError, subprocess.SubprocessError)):
        protocol.feed(line)
        protocol.result()


def test_cancel_silent_cli(monkeypatch):
    monkeypatch.setattr(
        cli,
        "command",
        lambda _: [sys.executable, "-I", "-c", "import time;time.sleep(20)"],
    )
    calls = iter([True, True, False])
    with pytest.raises(InterruptedError):
        cli.invoke("Codex", "hello", lambda _: next(calls))
