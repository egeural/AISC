"""Launched in a real macOS Terminal. Standard library only, isolated Python."""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

COMMANDS = {
    "Codex": [
        "/opt/homebrew/bin/codex",
        "--sandbox",
        "read-only",
        "--ask-for-approval",
        "on-request",
    ],
    "Claude Code": [
        "/opt/homebrew/bin/claude",
        "--safe-mode",
        "--permission-mode",
        "plan",
        "--tools",
        "Read,Glob,Grep",
    ],
}


def choose():
    result = subprocess.run(
        [
            "/usr/bin/osascript",
            "-e",
            'POSIX path of (choose folder with prompt "AISC: Select trusted project")',
        ],
        timeout=240,
        capture_output=True,
        check=True,
    )
    path = Path(result.stdout.decode().removesuffix("\n")).resolve(strict=True)
    if (
        not path.is_absolute()
        or path in (Path("/"), Path.home())
        or not str(path).isprintable()
    ):
        raise ValueError
    return path


def session(sock):
    stream = sock.makefile("rb")
    ticket = json.loads(stream.readline(1024 * 1024))
    provider = ticket["provider"]
    prompt = ticket["prompt"]
    command = COMMANDS[provider]
    if not os.access(command[0], os.X_OK):
        raise ValueError
    path = choose()
    # Pin the selected directory even if another process replaces the path.
    os.chdir(path)
    print(
        "\n--- Employee prompt begins ---\n" + prompt + "\n--- Employee prompt ends ---"
    )
    print(f"\nAISC project: {ticket['project']}\nEmployee: {ticket['employee']}")
    print(f"Working directory: {path}\nCLI: {provider} (planning / read-only)")
    print("This CLI can access project context beyond the imported files.")
    print("Content may go to the provider under your CLI account and usage limits.")
    print("Approve only a trusted folder. Use Ctrl+C in Terminal to stop the CLI.")
    if input("Type SEND to approve this prompt, or press Return to cancel: ") != "SEND":
        print("Cancelled. No prompt sent.")
        return
    if not os.path.samefile(".", path) or Path.cwd() != path:
        raise ValueError
    sock.sendall(b"SEND\n")
    if stream.readline(16) != b"OK\n":
        raise ValueError
    env = cli_environment(path)
    os.execve(command[0], [*command, "--", prompt], env)


def cli_environment(path):
    # Do not forward API keys, proxies, database settings or custom code loaders.
    env = {
        k: os.environ[k]
        for k in (
            "HOME",
            "USER",
            "LOGNAME",
            "LANG",
            "TERM",
            "TERM_PROGRAM",
            "TMPDIR",
            "LC_CTYPE",
            "COLORTERM",
        )
        if k in os.environ
    }
    env.update(
        PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        PWD=str(path),
        SHELL="/bin/zsh",
    )
    return env


def main():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(12)
        sock.connect(sys.argv[1])
        session(sock)


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        KeyboardInterrupt,
        EOFError,
        ValueError,
        KeyError,
        subprocess.SubprocessError,
    ):
        print("AISC launch cancelled, changed or expired. No prompt submitted by AISC.")
        sys.exit(1)
