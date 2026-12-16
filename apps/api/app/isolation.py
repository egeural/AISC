"""Worker-only Docker launcher for one fixed, offline fixture."""

import hashlib
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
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


def command(execution_id: UUID, cidfile: Path) -> list[str]:
    args = [
        "docker",
        "run",
        "--rm",
        "--pull=never",
        "--interactive",
        "--name",
        f"aisc-fixture-{execution_id}",
        "--label",
        f"aisc.execution={execution_id}",
        "--cidfile",
        str(cidfile),
        "--user=65534:65534",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--memory=64m",
        "--memory-swap=64m",
        "--cpus=0.5",
        "--pids-limit=32",
        "--log-driver=none",
        "--tmpfs=/workspace:rw,noexec,nosuid,nodev,size=1m,uid=65534,gid=65534,mode=0700",
        "--workdir=/workspace",
    ]
    # Docker client configuration can otherwise inject authenticated proxy URLs.
    for key in ("http_proxy", "https_proxy", "ftp_proxy", "all_proxy", "no_proxy"):
        args.extend(["--env", key + "=", "--env", key.upper() + "="])
    return [*args, IMAGE, "/bin/sh", "-c", SCRIPT]


def cleanup(cidfile: Path):
    if not cidfile.exists():
        return
    cid = cidfile.read_text().strip()
    if len(cid) != 64 or any(c not in "0123456789abcdef" for c in cid):
        raise IsolationError("Could not verify the container identity.")
    # --rm normally wins this race. Only target the ID Docker issued for this run.
    result = subprocess.run(["docker", "rm", "-f", cid], capture_output=True, timeout=5)
    if result.returncode and b"No such container" not in result.stderr:
        raise IsolationError("Container cleanup could not be confirmed.")


def generate(execution_id: UUID) -> bytes:
    try:
        template = FIXTURE.read_bytes()
        expected = template.replace(b"__COMPONENT__", b"WorkoutSummary")
        if not 0 < len(expected) <= MAX_BYTES:
            raise IsolationError("Fixture size outside the allowed range.")
        with TemporaryDirectory() as directory:
            cidfile = Path(directory) / "cid"
            try:
                result = subprocess.run(
                    command(execution_id, cidfile),
                    input=template,
                    capture_output=True,
                    timeout=15,
                    check=True,
                )
            except subprocess.SubprocessError:
                cleanup(cidfile)
                raise
        if result.stdout != expected:
            raise IsolationError("Container output did not match the fixture.")
        return result.stdout
    except (OSError, subprocess.SubprocessError) as exc:
        raise IsolationError(
            "Fixture failed. Check Docker and the pinned image."
        ) from exc


def checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
