"""Worker-only Docker launcher for restricted offline runtimes."""

import hashlib
import subprocess
from pathlib import Path
from uuid import UUID

IMAGE = "alpine@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f"
FILENAME = "WorkoutSummary.tsx"
FIXTURE = Path(__file__).with_name("fixtures") / (FILENAME + ".in")
MAX_BYTES = 8192

# No user-controlled arguments, environment variables, paths or shell interpolation.
SCRIPT = """set -eu
umask 077
test "$(id -u)" = 65534
test ! -e /var/run/docker.sock
test ! -e WorkoutSummary.tsx
sed 's/__COMPONENT__/WorkoutSummary/g' > WorkoutSummary.tsx
test -f WorkoutSummary.tsx
head -c 8193 WorkoutSummary.tsx
"""


class IsolationError(Exception):
    """Only static, safe descriptions may reach the event stream."""


def create_args(execution_id: UUID, owner: UUID, codex=False, stage=None) -> list[str]:
    space = "32m" if codex else "1m"
    memory = "3g" if stage == "generate" else "512m" if codex or stage else "64m"
    cpu = "4" if stage == "generate" else "1" if codex or stage else "0.5"
    args = [
        "create",
        "--rm",
        "--pull=never",
        "--interactive",
        "--name",
        f"aisc-fixture-{execution_id}",
        "--label",
        f"aisc.execution={execution_id}",
        "--label",
        f"aisc.worker={owner}",
        "--user=65534:65534",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        f"--memory={memory}",
        f"--memory-swap={memory}",
        f"--cpus={cpu}",
        "--pids-limit=96" if codex else "--pids-limit=32",
        "--log-driver=none",
        f"--tmpfs=/workspace:rw,noexec,nosuid,nodev,size={space},"
        "uid=65534,gid=65534,mode=0700",
        "--workdir=/app" if stage == "generate" else "--workdir=/workspace",
    ]
    # Docker client configuration can otherwise inject authenticated proxy URLs.
    for key in ("http_proxy", "https_proxy", "ftp_proxy", "all_proxy", "no_proxy"):
        args.extend(["--env", key + "=", "--env", key.upper() + "="])
    if stage == "syntax":
        return [*args, "aisc-check:1", "node", "/check/project.mjs"]
    if stage == "python":
        return [
            *args,
            "python@sha256:cacea6413405af7efdaae645a67f890109dc8a3b5f138162491a2e56e87306a8",
            "python",
            "-I",
            "-B",
            "-c",
            "import ast,json,sys\n"
            "for source in json.load(sys.stdin):\n"
            " tree=ast.parse(source)\n"
            " names=[n.name for n in tree.body if isinstance(n,"
            "(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))]\n"
            " if len(set(names))!=len(names):sys.exit(1)\n"
            "print('PASS')",
        ]
    if stage:
        return [*args, {"generate": "aisc-local:1", "check": "aisc-check:1"}[stage]]
    if codex:
        return [
            *args,
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=16m,uid=65534,gid=65534,mode=0700",
            "aisc-codex:0.178.0",
        ]
    return [*args, IMAGE, "/bin/sh", "-c", SCRIPT]


def checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def docker(*args: str) -> str:
    try:
        return subprocess.run(
            ["docker", *args], capture_output=True, check=True, timeout=4, text=True
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError) as exc:
        raise IsolationError("docker_error") from exc


def owned(execution_id: UUID, owner: UUID | None) -> str:
    """Filter by the persisted attempt, exact container name and worker identity."""
    filters = [
        "--filter",
        f"label=aisc.execution={execution_id}",
        "--filter",
        f"name=^/aisc-fixture-{execution_id}$",
    ]
    if owner:
        filters.extend(["--filter", f"label=aisc.worker={owner}"])
    cid = docker("ps", "-aq", "--no-trunc", *filters)
    if cid and (len(cid) != 64 or any(c not in "0123456789abcdef" for c in cid)):
        raise IsolationError("docker_error")
    return cid


def reconcile(execution_id: UUID, owner: UUID | None) -> bool:
    try:
        cid = owned(execution_id, owner)
        if cid:
            try:
                docker("rm", "-f", cid)
            except IsolationError:
                pass  # Auto-removal may have raced us. Verify independently.
        return not owned(execution_id, owner)
    except IsolationError:
        return False


def supervised(
    execution_id: UUID,
    owner: UUID,
    heartbeat,
    exchange=None,
    *,
    stage=None,
    payload=None,
) -> bytes:
    """Create first, then fence the start by the immutable container ID."""
    template = FIXTURE.read_bytes()
    expected = template.replace(b"__COMPONENT__", b"WorkoutSummary")
    if not 0 < len(expected) <= MAX_BYTES:
        raise IsolationError("invalid_output")
    if not heartbeat():
        raise IsolationError("worker_lost")
    cid = docker(*create_args(execution_id, owner, exchange is not None, stage))
    if not cid or owned(execution_id, owner) != cid or not heartbeat():
        raise IsolationError("worker_lost")
    with subprocess.Popen(
        ["docker", "start", "-ai", cid],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    ) as process:
        try:
            data = payload if stage else template
            if exchange:
                output = exchange(process)
                try:
                    if process.wait(timeout=2):
                        raise IsolationError("runtime_error")
                except subprocess.TimeoutExpired:
                    raise IsolationError("runtime_error") from None
                return output
            while True:
                try:
                    output, _ = process.communicate(input=data, timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    data = None
                    if not heartbeat():
                        raise IsolationError("worker_lost") from None
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    if process.returncode:
        raise IsolationError("runtime_error")
    if stage:
        return output
    if output != expected:
        raise IsolationError("invalid_output")
    return output
