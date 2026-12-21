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
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from sqlalchemy import DateTime, ForeignKey, String, func, select, update
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.database import engine
from app.employees import Base, Employee, Input
from app.executions import ACTIVE, Conflict, Execution, control
from app.project_files import SENSITIVE, allowed
from app.projects import Project
from app.runtimes import REVIEWABLE
from app.tasks import Task, eligible_member

LIFETIME = 300
slot = threading.BoundedSemaphore(1)
BINARIES = {
    "Codex": "/opt/homebrew/bin/codex",
    "Claude Code": "/opt/homebrew/bin/claude",
}


class Handoff(Base):
    __tablename__ = "terminal_handoffs"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    task_version: Mapped[int]
    provider: Mapped[str] = mapped_column(String(16))
    employee: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(16), default="waiting")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.clock_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=func.clock_timestamp(),
        onupdate=func.clock_timestamp(),
    )
    note: Mapped[str | None] = mapped_column(String(2000))


class Outcome(Input):
    decision: Literal["completed", "revise"]
    checks: list[StrictInt] = Field(max_length=30)
    note: str = Field(min_length=1, max_length=2000)

    @field_validator("note")
    @classmethod
    def safe_note(cls, note):
        if SENSITIVE.search(note) or any(
            not c.isprintable() and c not in "\n\t" for c in note
        ):
            raise ValueError("Remove possible credentials or control characters.")
        return note


def history(db, tid):
    now = db.scalar(select(func.clock_timestamp()))
    rows = db.scalars(
        select(Handoff)
        .where(Handoff.task_id == tid)
        .order_by(Handoff.created_at.desc())
    )
    for row in rows:
        status = row.status
        if status == "waiting" and now >= row.created_at + timedelta(seconds=LIFETIME):
            status = "expired"
        yield dict(
            id=row.id,
            provider=row.provider,
            employee=row.employee,
            task_version=row.task_version,
            status=status,
            created_at=row.created_at,
            updated_at=row.updated_at,
            note=row.note,
        )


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


def available_task(db: Session, tid: UUID, version: int):
    if control(db).paused:
        raise Conflict("Emergency stop is active.")
    task = db.get(Task, tid, with_for_update=True)
    if not task or task.version != version or task.status != "pending":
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
            and last.snapshot["runtime"] in REVIEWABLE
            and not last.review
        )
    ):
        raise Conflict("Finish the active attempt or review first.")
    return task


def review(db, tid, hid, data: Outcome):
    handoff = db.get(Handoff, hid)
    if not handoff or handoff.task_id != tid or handoff.status != "approved":
        raise Conflict("Select an approved Terminal handoff.")
    # The same task lock and version guard serialize reviews with worker admissions.
    task = available_task(db, tid, handoff.task_version)
    if data.decision == "completed":
        if sorted(data.checks) != list(range(len(task.acceptance_criteria))):
            raise Conflict("Confirm each acceptance criterion.")
        task.status = "completed"
    task.version += 1
    handoff.status = data.decision
    handoff.note = data.note


def verify(db: Session, tid: UUID, request: Request):
    task = available_task(db, tid, request.version)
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


def close_waiting(hid, status):
    with Session(engine) as db, db.begin():
        db.execute(
            update(Handoff)
            .where(Handoff.id == hid, Handoff.status == "waiting")
            .values(status=status)
        )


def serve(listener, folder, tid, request, preview, deadline, hid):
    status = "cancelled"
    try:
        with listener:
            listener.settimeout(max(0.1, deadline - time.monotonic()))
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(max(0.1, deadline - time.monotonic()))
                conn.sendall(json.dumps(preview).encode() + b"\n")
                if conn.makefile("rb").readline(16) != b"SEND\n":
                    return
                status = "blocked"
                with Session(engine) as db, db.begin():
                    current = verify(db, tid, request)
                    if current != preview or time.monotonic() >= deadline:
                        return
                    handoff = db.get(Handoff, hid, with_for_update=True)
                    if handoff.status != "waiting":
                        return
                    handoff.status = "approved"
                status = "approved"
                if time.monotonic() < deadline:
                    conn.sendall(b"OK\n")
    except Exception:
        # Close the channel on expiry, cancellation, DB failure or stale state.
        # Do not serialize task contents, connection errors or diagnostics.
        return
    finally:
        folder.cleanup()
        slot.release()
        if status != "approved":
            close_waiting(hid, "expired" if time.monotonic() >= deadline else status)


def launch(tid, request, preview, hid):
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
            args=(
                listener,
                folder,
                tid,
                request,
                preview,
                time.monotonic() + LIFETIME,
                hid,
            ),
            daemon=True,
        ).start()
    except (OSError, subprocess.SubprocessError, RuntimeError):
        if listener:
            listener.close()
        if folder:
            folder.cleanup()
        slot.release()
        raise Conflict("Could not open Terminal. Use Copy prompt instead.") from None
