from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict
from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.employees import Base, Employee, EmployeeView
from app.project_files import capture
from app.projects import Project, ProjectFiles
from app.runtimes import INSPECTIONS, LOCAL, REVIEWABLE, RUNTIMES, TOKENS
from app.tasks import Task, eligible_member

ACTIVE = ("queued", "running", "stopping")
MAX_RETRIES = 2
RETRYABLE = {
    "local_check",
    "local_disabled",
    "offline_limit",
    "ineligible",
    "worker_lost",
    "deadline",
    "docker_error",
    "runtime_error",
}


class Control(Base):
    __tablename__ = "execution_control"
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    paused: Mapped[bool]
    daily_limit: Mapped[int] = mapped_column(server_default="30")
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def control(db: Session) -> Control:
    # Serialize stop, admission, and worker claims before locking tasks.
    return db.get(Control, 1, with_for_update=True)


class Event(Base):
    __tablename__ = "execution_events"

    execution_id: Mapped[UUID] = mapped_column(
        ForeignKey("executions.id"), primary_key=True
    )
    sequence: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(48))
    message: Mapped[str] = mapped_column(String(240))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now()
    )


class Artifact(Base):
    __tablename__ = "artifacts"
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    execution_id: Mapped[UUID] = mapped_column(ForeignKey("executions.id"), unique=True)
    filename: Mapped[str] = mapped_column(String(128))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[str] = mapped_column(Text, deferred=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now()
    )


class ArtifactView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    filename: str
    size_bytes: int
    sha256: str


class OfflineUsage(Base):
    __tablename__ = "offline_usage"
    execution_id: Mapped[UUID] = mapped_column(
        ForeignKey("executions.id"), primary_key=True
    )
    employee_id: Mapped[UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    state: Mapped[str] = mapped_column(String(16))
    reserved: Mapped[int]
    input_tokens: Mapped[int | None]
    cached_input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]


class UsageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    synthetic: Literal[True] = True
    state: str
    reserved: int
    input_tokens: int | None
    cached_input_tokens: int | None
    output_tokens: int | None


def committed_tokens(db: Session, employee_id: UUID) -> int:
    return (
        db.scalar(
            select(func.sum(OfflineUsage.reserved)).where(
                OfflineUsage.employee_id == employee_id,
                OfflineUsage.state != "released",
            )
        )
        or 0
    )


class Execution(Base):
    __tablename__ = "executions"
    __table_args__ = (
        UniqueConstraint("task_id", "request_version"),
        UniqueConstraint("task_id", "attempt"),
        Index(
            "one_active_per_task",
            "task_id",
            unique=True,
            postgresql_where=text("status IN ('queued','running','stopping')"),
        ),
        Index(
            "one_simulation_running",
            "status",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"))
    worker_id: Mapped[UUID | None]
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failure_code: Mapped[str | None] = mapped_column(String(40))
    retry_count: Mapped[int] = mapped_column(default=0, server_default="0")
    review: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    request_version: Mapped[int]
    attempt: Mapped[int]
    snapshot: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_step_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now()
    )
    events: Mapped[list[Event]] = relationship(order_by=Event.sequence, lazy="selectin")

    usage: Mapped[OfflineUsage | None] = relationship(lazy="selectin")
    artifact: Mapped[Artifact | None] = relationship(lazy="selectin")

    def record(self, kind: str, message: str):
        self.events.append(
            Event(sequence=len(self.events) + 1, kind=kind, message=message)
        )

    def finish(self, status: str, message: str):
        self.status = status
        self.finished_at = func.now()
        self.record("execution." + status, message)


class EventView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    sequence: int
    kind: str
    message: str
    created_at: datetime


class ExecutionView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    task_id: UUID
    attempt: int
    status: Literal[
        "queued",
        "running",
        "stopping",
        "timed_out",
        "interrupted",
        "succeeded",
        "failed",
        "cancelled",
    ]
    heartbeat_at: datetime | None
    deadline_at: datetime | None
    failure_code: str | None
    retry_count: int
    can_retry: bool
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    events: list[EventView]
    employee_name: str
    employee_version: int
    runtime: str
    review: dict | None
    usage: UsageView | None
    artifact: ArtifactView | None

    @classmethod
    def from_run(cls, run: Execution):
        employee = run.snapshot["employee"]
        return cls(
            **{
                key: getattr(run, key)
                for key in (
                    "id",
                    "task_id",
                    "attempt",
                    "status",
                    "created_at",
                    "started_at",
                    "finished_at",
                    "events",
                    "heartbeat_at",
                    "deadline_at",
                    "failure_code",
                    "retry_count",
                    "artifact",
                    "usage",
                    "review",
                )
            },
            can_retry=run.status not in ACTIVE
            and run.failure_code in RETRYABLE
            and run.retry_count < MAX_RETRIES,
            employee_name=employee["name"],
            employee_version=employee["version"],
            runtime=run.snapshot["runtime"],
        )


class Conflict(Exception):
    pass


def local_count(db):
    return db.scalar(
        select(func.count())
        .select_from(Execution)
        .where(
            Execution.snapshot["runtime"].astext.in_(LOCAL),
            Execution.created_at >= func.date_trunc("day", func.now(), "UTC"),
        )
    )


def enqueue(
    db: Session,
    task: Task,
    version: int,
    runtime: str = "fake-v1",
    targets=None,
    file_revision=None,
) -> Execution:
    # Caller holds the task lock. Replays return the original, even after completion.
    if runtime not in RUNTIMES:
        raise Conflict("Unsupported runtime.")
    attempts = select(Execution).where(Execution.task_id == task.id)
    replay = db.scalar(attempts.where(Execution.request_version == version))
    if replay:
        copy = replay.snapshot.get("copy", {})
        if (
            replay.snapshot["runtime"] != runtime
            or copy.get("targets", []) != (targets or [])
            or copy.get("revision") != file_revision
        ):
            raise Conflict("That task version already requested a different runtime.")
        return replay
    if task.status != "pending" or version != task.version:
        raise Conflict("Refresh and select a pending task.")
    last = db.scalar(attempts.order_by(Execution.attempt.desc()).limit(1))
    if last and last.status in ACTIVE:
        raise Conflict("An execution is already active.")
    if not eligible_member(db, task.project_id, task.employee_id):
        raise Conflict("The assignee is no longer eligible.")
    if (
        last
        and last.snapshot["runtime"] in REVIEWABLE
        and last.status == "succeeded"
        and not last.review
    ):
        raise Conflict("Review the current result before starting again.")
    parent = None
    if task.depends_on:
        if runtime == "local-plan":
            raise Conflict("Only independent tasks can be split into a plan.")
        if db.get(Task, task.depends_on).status not in ("completed", "planned"):
            raise Conflict("Complete the predecessor first.")
        parent = db.scalar(
            select(Execution).where(
                Execution.task_id == task.depends_on,
                Execution.review["decision"].astext == "accept",
            )
        )
    retries = 0
    previous = db.scalar(
        attempts.where(Execution.snapshot["runtime"].astext == runtime)
        .order_by(Execution.attempt.desc())
        .limit(1)
    )
    if previous and previous.status in ("failed", "interrupted", "timed_out"):
        if previous.failure_code not in RETRYABLE:
            raise Conflict("This failure requires review before another run.")
        retries = previous.retry_count + 1
        if retries > MAX_RETRIES:
            raise Conflict("Retry limit reached for this task and runtime.")
    employee = db.get(Employee, task.employee_id)
    run = Execution(
        task_id=task.id,
        request_version=version,
        attempt=last.attempt + 1 if last else 1,
        status="queued",
        retry_count=retries,
        snapshot={
            "runtime": runtime,
            "employee": EmployeeView.model_validate(employee).model_dump(mode="json"),
            "task": {
                "title": task.title,
                "description": task.description,
                "project_id": str(task.project_id),
                "acceptance_criteria": task.acceptance_criteria,
            },
        },
    )
    if runtime in LOCAL:
        if not employee.local_enabled:
            raise Conflict("Local AI disabled for this employee.")
        if local_count(db) >= db.get(Control, 1).daily_limit:
            raise Conflict("Local daily attempt limit reached.")
        run.snapshot["project"] = db.get(Project, task.project_id).objective
        if parent and parent.artifact and parent.snapshot["runtime"] not in INSPECTIONS:
            run.snapshot["base_is_plan"] = parent.snapshot["runtime"] == "local-plan"
            run.snapshot["base"] = parent.artifact.content
            run.snapshot["handoff"] = str(parent.artifact.id)
        elif task.source:
            run.snapshot["base"] = task.source
        revision = db.scalar(
            attempts.where(
                Execution.snapshot["runtime"].astext == runtime,
                Execution.review["decision"].astext == "revise",
            )
            .order_by(Execution.attempt.desc())
            .limit(1)
        )
        if revision:
            run.snapshot["base_is_plan"] = False
            run.snapshot["base"] = revision.artifact.content
            run.snapshot["feedback"] = revision.review["note"]
        if retries and previous.failure_code == "local_check":
            run.snapshot["retry_hint"] = (
                "Simplify the output. Follow the required format precisely."
                if retries == 1
                else "Start over with the smallest possible valid solution."
            )
    if runtime == "local-plan":
        row = db.get(ProjectFiles, task.project_id)
        if row:
            run.snapshot["manifest"] = ", ".join(sorted(row.files))[:1200]
    if runtime == "local-project":
        try:
            run.snapshot["copy"] = capture(db, task, targets or [], file_revision)
        except ValueError as exc:
            raise Conflict(str(exc)) from None
    elif targets or file_revision:
        raise Conflict("Select project mode for files.")
    if RUNTIMES[runtime].synthetic_inference:
        if committed_tokens(db, employee.id) + TOKENS > employee.offline_token_limit:
            raise Conflict(
                "Offline allowance exhausted. Raise the employee’s token limit."
            )
        run.usage = OfflineUsage(
            employee_id=employee.id, state="reserved", reserved=TOKENS
        )
    task.version += 1
    if retries:
        run.snapshot["retry_of"] = str(previous.id)
    run.record("execution.queued", "Execution queued for the local worker.")
    db.add(run)
    db.flush()
    return run


def stop(run: Execution, reason: str) -> None:
    if run.status not in ("queued", "running"):
        return
    if run.usage and run.usage.state in ("reserved", "authorized"):
        run.usage.state = "released" if run.usage.state == "reserved" else "unknown"
    run.failure_code = reason
    if run.status == "running" and run.snapshot["runtime"] != "fake-v1":
        run.status = "stopping"
        run.record(
            "execution.stopping",
            "Stopping the read-only CLI."
            if run.snapshot["runtime"] in INSPECTIONS
            else "Waiting for Docker cleanup confirmation.",
        )
        run.next_step_at = func.now()
    else:
        finish_stop(run)


def finish_stop(run: Execution):
    status, message = {
        "local_check": (
            "failed",
            "Local output failed validation. Review the task and retry.",
        ),
        "local_disabled": ("failed", "Local AI disabled for this employee."),
        "unsupported": ("failed", "Unsupported runtime. Review required."),
        "offline_limit": ("failed", "Offline allowance revoked."),
        "deadline": ("timed_out", "Execution deadline exceeded."),
        "worker_lost": ("interrupted", "Worker heartbeat expired."),
        "cancelled": ("cancelled", "Execution cancelled."),
        "emergency": ("cancelled", "Stopped by the emergency switch."),
        "ineligible": ("failed", "Assignment no longer eligible."),
        "invalid_output": ("failed", "Artifact validation failed. Review required."),
        "docker_error": (
            "failed",
            "Docker failure. Check the daemon and pinned image.",
        ),
        "cli_error": (
            "failed",
            "CLI failed. Check installation, sign-in and account limits.",
        ),
        "cli_output": (
            "failed",
            "Reply missing, too large, invalid or sensitive. Output withheld.",
        ),
        "folder_changed": (
            "failed",
            "The selected folder became unavailable or exceeded its limits.",
        ),
        "runtime_error": ("failed", "Isolated runtime failed."),
    }[run.failure_code]
    run.finish(status, message)


def cancel_active(db: Session, task_id: UUID) -> bool:
    active = db.scalar(
        select(Execution)
        .where(Execution.task_id == task_id, Execution.status.in_(ACTIVE))
        .with_for_update()
    )
    if active:
        stop(active, "cancelled")
        return active.status == "stopping"
    return False
