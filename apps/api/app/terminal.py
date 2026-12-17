"""A one-shot handoff to the user's Terminal. No prompt written to disk."""

import hashlib
import json
import os
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import engine
from app.employees import Employee
from app.executions import ACTIVE, Conflict, Execution, control
from app.project_files import SENSITIVE, allowed
from app.projects import Project
from app.tasks import Task, eligible_member

LIFETIME = 300
slot = threading.BoundedSemaphore(1)
BINARIES = {
    "Codex": "/opt/homebrew/bin/codex",
    "Claude Code": "/opt/homebrew/bin/claude",
}


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: Literal["Codex", "Claude Code"]
    targets: list[str] = Field(max_length=5)
    version: int = Field(strict=True, ge=1)
    digest: str = Field(pattern="^[a-f0-9]{64}$")


def build_prompt(project, employee, task, targets):
    return "\n".join(
        filter(
            None,
            [
                "Project: " + project.name,
                project.objective,
                f"Employee: {employee.name} · {employee.role}",
                employee.personality,
                employee.instructions,
                "Task: " + task.title,
                task.description,
                "Acceptance criteria:",
                *("- " + c for c in task.acceptance_criteria),
                "Target files: " + ", ".join(targets)
                if targets
                else "Identify the relevant files first.",
                "Review the project and propose a plan. Preserve existing edits. "
                "Ask before "
                "modifying files, running commands or contacting external services. "
                "Report changed files and tests.",
            ],
        )
    )


def verify(db: Session, tid: UUID, request: Request):
    if control(db).paused:
        raise Conflict("Emergency stop is active.")
    task = db.get(Task, tid, with_for_update=True)
    if not task or task.version != request.version or task.status != "pending":
        raise Conflict("Refresh and select a pending task.")
    if task.depends_on and db.get(Task, task.depends_on).status not in (
        "completed",
        "planned",
    ):
        raise Conflict("Wait for the predecessor.")
    if not eligible_member(db, task.project_id, task.employee_id):
        raise Conflict("Employee no longer eligible.")
    last = db.scalar(
        select(Execution)
        .where(Execution.task_id == tid)
        .order_by(Execution.attempt.desc())
        .limit(1)
    )
    if last and (
        last.status in ACTIVE
        or (
            last.status == "succeeded"
            and last.snapshot["runtime"].startswith("local-")
            and not last.review
        )
    ):
        raise Conflict("Finish the active attempt or review first.")
    employee = db.get(Employee, task.employee_id)
    project = db.get(Project, task.project_id)
    if not all(map(allowed, request.targets)):
        raise Conflict("Invalid target path.")
    prompt = build_prompt(project, employee, task, request.targets)
    if hashlib.sha256(prompt.encode()).hexdigest() != request.digest:
        raise Conflict("Prompt changed. Refresh the page and review again.")
    if SENSITIVE.search(prompt) or any(
        not c.isprintable() and c not in "\n\t" for c in prompt
    ):
        raise Conflict("Remove possible credentials or control characters first.")
    return {
        "provider": request.provider,
        "prompt": prompt,
        "project": project.name,
        "employee": employee.name,
        "versions": [project.version, employee.version],
    }


def serve(listener, folder, tid, request, preview, deadline):
    try:
        with listener:
            listener.settimeout(max(0.1, deadline - time.monotonic()))
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(max(0.1, deadline - time.monotonic()))
                conn.sendall(json.dumps(preview).encode() + b"\n")
                if conn.makefile("rb").readline(16) != b"SEND\n":
                    return
                with Session(engine) as db, db.begin():
                    current = verify(db, tid, request)
                if current == preview and time.monotonic() < deadline:
                    conn.sendall(b"OK\n")
    except Exception:
        # Close the channel on expiry, cancellation, DB failure or stale state.
        # Do not serialize task contents, connection errors or diagnostics.
        return
    finally:
        folder.cleanup()
        slot.release()


def launch(tid, request, preview):
    if sys.platform != "darwin" or not os.access(BINARIES[request.provider], os.X_OK):
        raise Conflict(
            "CLI unavailable. Check the macOS installation or copy the prompt."
        )
    if not slot.acquire(blocking=False):
        raise Conflict("Finish the pending Terminal approval or wait five minutes.")
    folder = listener = None
    try:
        folder = tempfile.TemporaryDirectory(prefix="aisc-", dir="/tmp")
        path = Path(folder.name)
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        channel = str(path / "request")
        listener.bind(channel)
        listener.listen(1)
        launcher = path / "AISC.command"
        helper = Path(__file__).with_name("terminal_client.py").resolve()
        # Only trusted installation paths and a random private socket name.
        command = shlex.join([sys.executable, "-I", str(helper), channel])
        launcher.write_text("#!/bin/sh\nexec " + command + "\n")
        launcher.chmod(0o700)
        subprocess.run(
            ["/usr/bin/open", "-a", "Terminal", str(launcher)],
            check=True,
            timeout=8,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        threading.Thread(
            target=serve,
            args=(listener, folder, tid, request, preview, time.monotonic() + LIFETIME),
            daemon=True,
        ).start()
    except (OSError, subprocess.SubprocessError, RuntimeError):
        if listener:
            listener.close()
        if folder:
            folder.cleanup()
        slot.release()
        raise Conflict("Could not open Terminal. Use Copy prompt instead.") from None
