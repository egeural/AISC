"""Run one non-interactive CLI in an empty directory with an approved stdin snapshot."""

import json
import os
import selectors
import signal
import subprocess
import tempfile
import time

from app.inspection_source import safe
from app.terminal import BINARIES
from app.terminal_client import cli_environment


def command(provider):
    binary = BINARIES[provider]
    if provider == "Codex":
        return [
            binary,
            "-a",
            "never",
            "--disable",
            "shell_tool",
            "--disable",
            "plugins",
            "--disable",
            "computer_use",
            "-c",
            'web_search="disabled"',
            "exec",
            "--sandbox",
            "read-only",
            "--no-subagents",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--ephemeral",
            "--json",
            "-",
        ]
    return [
        binary,
        "-p",
        "--restricted",
        "--safe-mode",
        "--strict-mcp-config",
        "--tools",
        "",
        "--no-session-persistence",
        "--verbose",
        "--output-format",
        "stream-json",
    ]


class Protocol:
    def __init__(self, provider):
        self.provider = provider
        self.answer = ""
        self.finished = False
        self.events = []

    def feed(self, line):
        if not line.strip():
            return
        data = json.loads(line)
        kind = data["type"]
        if self.provider == "Codex":
            if kind in ("turn.failed", "error"):
                raise subprocess.SubprocessError
            if kind == "turn.started":
                self.events.append(("inspection.started", "Codex started the review."))
            if kind == "item.completed" and data["item"]["type"] == "agent_message":
                self.answer = data["item"]["text"]
                self.events.append(("inspection.message", "Codex returned a message."))
            if kind == "turn.completed":
                self.finished = True
        else:
            if kind == "system" and data.get("subtype") == "init":
                self.events.append(("inspection.started", "Claude Code initialized."))
            if kind == "assistant":
                self.events.append(
                    ("inspection.message", "Claude Code returned a message.")
                )
            if kind == "result":
                if data.get("is_error") or data.get("subtype") != "success":
                    raise subprocess.SubprocessError
                self.answer = data["result"]
                self.finished = True

    def result(self):
        if (
            not self.finished
            or not isinstance(self.answer, str)
            or not self.answer.strip()
        ):
            raise ValueError
        if len(self.answer.encode()) > 65536 or not safe(self.answer):
            raise ValueError
        return self.answer


def invoke(provider, prompt, pulse):
    protocol = Protocol(provider)
    with tempfile.TemporaryDirectory(prefix="aisc-review-", dir="/tmp") as cwd:
        if not pulse([]):
            raise InterruptedError
        with subprocess.Popen(
            command(provider),
            cwd=cwd,
            env=cli_environment(cwd),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        ) as process:
            try:
                pump(process, prompt.encode(), protocol, pulse)
                if process.wait(timeout=3) != 0:
                    raise subprocess.SubprocessError
                return protocol.result()
            finally:
                if process.poll() is None:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass


def pump(process, payload, protocol, pulse):
    buffer = b""
    total = 0
    deadline = time.monotonic() + 300
    next_check = 0
    with selectors.DefaultSelector() as selector:
        for stream, mode in (
            (process.stdin, selectors.EVENT_WRITE),
            (process.stdout, selectors.EVENT_READ),
        ):
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, mode)
        while True:
            now = time.monotonic()
            if now > deadline:
                raise TimeoutError
            if now >= next_check:
                if not pulse(protocol.events):
                    raise InterruptedError
                protocol.events.clear()
                next_check = now + 1
            for key, _ in selector.select(timeout=0.25):
                if key.fileobj == process.stdin:
                    payload = payload[os.write(key.fd, payload[:4096]) :]
                    if not payload:
                        selector.unregister(process.stdin)
                        process.stdin.close()
                    continue
                chunk = os.read(key.fd, 65536)
                total += len(chunk)
                if total > 2097152:
                    raise ValueError
                if not chunk:
                    protocol.feed(buffer)
                    if not pulse(protocol.events):
                        raise InterruptedError
                    return
                lines = (buffer + chunk).split(b"\n")
                buffer = lines.pop()
                for line in lines:
                    protocol.feed(line)
