"""Single-slot scheduler. Docker calls never hold a database transaction."""

import logging
import time
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.codex_offline import exchange
from app.database import engine
from app.employees import Employee
from app.executions import (
    ACTIVE,
    Artifact,
    Execution,
    committed_tokens,
    control,
    finish_stop,
    stop,
)
from app.fake_runtime import steps
from app.isolation import (
    FILENAME,
    IsolationError,
    checksum,
    docker,
    reconcile,
    supervised,
)
from app.local_runtime import generate
from app.runtimes import CODEX, INSPECTIONS, LOCAL, RUNTIMES, TOKENS
from app.tasks import Task, eligible_member

SCHEDULER_LOCK = 0x41495343
WORKER = uuid4()
LEASE = timedelta(seconds=10)
DURATION = timedelta(seconds=30)


def locked_pair(db: Session, execution_id: UUID):
    task_id = db.scalar(select(Execution.task_id).where(Execution.id == execution_id))
    task = db.get(Task, task_id, with_for_update=True)
    run = db.get(Execution, execution_id, with_for_update=True)
    return task, run


def check_run(db: Session, task: Task, run: Execution, now):
    if run.snapshot["runtime"] not in RUNTIMES:
        stop(run, "unsupported")
        return False
    if run.status == "running":
        if run.deadline_at and now >= run.deadline_at:
            stop(run, "deadline")
            return False
        if RUNTIMES[run.snapshot["runtime"]].isolated and (
            not run.heartbeat_at or now - run.heartbeat_at >= LEASE
        ):
            stop(run, "worker_lost")
            return False
    if task.status != "pending" or not eligible_member(
        db, task.project_id, task.employee_id
    ):
        stop(run, "ineligible")
        return False
    if (
        run.snapshot["runtime"] in LOCAL
        and not db.get(Employee, task.employee_id).local_enabled
    ):
        stop(run, "local_disabled")
        return False
    if run.snapshot["runtime"] == CODEX:
        employee = db.get(Employee, task.employee_id)
        if (
            not run.usage
            or run.usage.employee_id != employee.id
            or run.usage.reserved != TOKENS
            or committed_tokens(db, employee.id) > employee.offline_token_limit
        ):
            stop(run, "offline_limit")
            return False
    return True


def tick(db: Session):
    if not db.scalar(select(func.pg_try_advisory_xact_lock(SCHEDULER_LOCK))):
        return None
    switch = control(db)
    now = db.scalar(select(func.clock_timestamp()))
    if not switch.heartbeat_at or now - switch.heartbeat_at >= timedelta(seconds=2):
        switch.heartbeat_at = now
    candidate = db.scalar(
        select(Execution.id)
        .where(Execution.status.in_(ACTIVE))
        .order_by((Execution.status == "queued"), Execution.created_at, Execution.id)
        .limit(1)
    )
    if not candidate:
        return None
    task, run = locked_pair(db, candidate)
    if run.status not in ACTIVE:
        return None
    if switch.paused:
        stop(run, "emergency")
    if run.snapshot["runtime"] in INSPECTIONS:
        # The API owns the native selection in memory. Never replay a provider call.
        if not run.heartbeat_at or now - run.heartbeat_at >= timedelta(seconds=20):
            stop(run, "worker_lost")
            finish_stop(run)
            if task.status == "cancelling":
                task.status = "cancelled"
                task.version += 1
        return None
    if run.status == "stopping":
        return (run.id, "cleanup") if now >= run.next_step_at else None
    if run.status not in ACTIVE or not check_run(db, task, run, now):
        return run.id, run.events[-1].kind
    isolated = RUNTIMES[run.snapshot["runtime"]].isolated
    if run.status == "queued":
        run.status = "running"
        run.started_at = now
        run.deadline_at = now + (
            timedelta(seconds=180) if run.snapshot["runtime"] in LOCAL else DURATION
        )
        run.worker_id = WORKER
        run.heartbeat_at = now
        if isolated:
            if run.snapshot["runtime"] in LOCAL:
                run.record(
                    "local.claimed",
                    "Generating with Qwen2.5 Coder 1.5B in offline Docker.",
                )
                if run.snapshot.get("handoff"):
                    run.record(
                        "handoff.loaded", "Loaded approved predecessor artifact."
                    )
                return run.id, "local.claimed"
            if run.snapshot["runtime"] == CODEX:
                run.record(
                    "codex.claimed",
                    "Starting offline Codex CLI 0.178.0 with shell tools disabled.",
                )
                return run.id, "codex.claimed"
            run.record("fixture.claimed", "Starting a restricted Docker workspace.")
            return run.id, "fixture.claimed"
    elif isolated:
        return None
    # Fake steps are checkpointed and have no external side effects.
    run.worker_id = WORKER
    run.heartbeat_at = now
    if now < run.next_step_at:
        return None
    kind, message = steps(run.snapshot)[len(run.events) - 1]
    if kind == "execution.succeeded":
        run.finish("succeeded", message)
    else:
        run.record(kind, message)
        run.next_step_at = now + timedelta(seconds=2)
    return run.id, kind


def heartbeat(execution_id: UUID, *, grant=False, counts=None, event=None) -> bool:
    with Session(engine) as db, db.begin():
        switch = control(db)
        task, run = locked_pair(db, execution_id)
        now = db.scalar(select(func.clock_timestamp()))
        switch.heartbeat_at = now
        if run.status != "running" or run.worker_id != WORKER or switch.paused:
            return False
        if not check_run(db, task, run, now):
            return False
        if event:
            run.record(*event)
        if grant or counts is not None:
            usage = run.usage
            if run.snapshot["runtime"] != CODEX or usage.state != (
                "reserved" if grant else "authorized"
            ):
                return False
            if grant:
                usage.state = "authorized"
                run.record("mock.authorized", "Authorized one private mock request.")
            else:
                usage.input_tokens, usage.cached_input_tokens, usage.output_tokens = (
                    counts
                )
                usage.state = "recorded"
                run.record("mock.usage", "Synthetic token usage recorded.")
        run.heartbeat_at = now
        return True


def complete(
    db: Session,
    execution_id: UUID,
    output: bytes | None,
    error: str | None,
    *,
    removed: bool,
    owner: UUID,
):
    task, run = locked_pair(db, execution_id)
    if run.status not in ("running", "stopping") or run.worker_id != owner:
        return
    now = db.scalar(select(func.clock_timestamp()))
    if run.status == "running" and check_run(db, task, run, now):
        if (
            run.snapshot["runtime"] == CODEX
            and run.usage.state != "recorded"
            and not error
        ):
            error = "invalid_output"
        if error or output is None or not removed:
            stop(run, error or "docker_error")
    if not removed:
        if run.events[-1].kind != "cleanup.pending":
            run.record(
                "cleanup.pending", "Cannot verify removal. Retrying Docker cleanup."
            )
        run.next_step_at = now + timedelta(seconds=3)
        return
    run.record("workspace.cleaned", "Confirmed no execution container remains.")
    if run.status == "stopping":
        finish_stop(run)
        if task.status == "cancelling":
            task.status = "cancelled"
            task.version += 1
        return
    run.artifact = Artifact(
        filename={
            "local-project": "Changes.json",
            "local-plan": "Plan.json",
            "local-coder": "Component.tsx",
        }.get(run.snapshot["runtime"], FILENAME),
        size_bytes=len(output),
        sha256=checksum(output),
        content=output.decode(),
    )
    if run.snapshot["runtime"] in LOCAL:
        run.record("artifact.created", f"Saved {run.artifact.filename} for review.")
        run.finish("succeeded", "Checks passed. Waiting for human review.")
        return
    run.record("artifact.created", "Verified and saved WorkoutSummary.tsx.")
    message = (
        "Offline Codex returned the fixed sample."
        if run.usage
        else "Fixture generated."
    )
    run.finish("succeeded", message + " Task acceptance checks were not run.")


def process_isolated(execution_id: UUID, launch: bool):
    with Session(engine) as db:
        run = db.get(Execution, execution_id)
        snapshot = run.snapshot
        owner = run.worker_id
        if run.status not in ("running", "stopping"):
            return
    output = error = None
    try:
        if launch:

            def pulse():
                return heartbeat(execution_id)

            def adapter(process):
                return exchange(
                    process,
                    snapshot,
                    pulse,
                    lambda: heartbeat(execution_id, grant=True),
                    lambda counts: heartbeat(execution_id, counts=counts),
                )

            if snapshot["runtime"] in LOCAL:
                output = generate(
                    execution_id,
                    WORKER,
                    snapshot,
                    pulse,
                    lambda event: heartbeat(execution_id, event=event),
                )
            else:
                output = supervised(
                    execution_id,
                    WORKER,
                    pulse,
                    adapter if snapshot["runtime"] == CODEX else None,
                )
    except IsolationError as exc:
        error = str(exc)
    except OSError:
        error = "runtime_error"
    finally:
        removed = reconcile(execution_id, owner)
    with Session(engine) as db, db.begin():
        complete(db, execution_id, output, error, removed=removed, owner=owner)


def sweep_orphans():
    """Catch late Docker creates even if an earlier cleanup saw no container."""
    try:
        labels = docker(
            "ps",
            "-a",
            "--filter",
            "label=aisc.worker",
            "--filter",
            "label=aisc.execution",
            "--format",
            '{{.Label "aisc.execution"}}',
        )
    except IsolationError:
        return
    for label in labels.splitlines():
        try:
            eid = UUID(label)
        except ValueError:
            continue
        with Session(engine) as db:
            owner = db.scalar(
                select(Execution.worker_id).where(
                    Execution.id == eid,
                    Execution.status.not_in(ACTIVE),
                    Execution.snapshot["runtime"].astext.in_(
                        [name for name, r in RUNTIMES.items() if r.isolated]
                    ),
                )
            )
        if owner and not reconcile(eid, owner):
            logging.warning("execution_id=%s event=orphan.cleanup_pending", eid)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    next_sweep = 0
    while True:
        try:
            if time.monotonic() >= next_sweep:
                sweep_orphans()
                next_sweep = time.monotonic() + 30
            with Session(engine) as db, db.begin():
                result = tick(db)
            if result:
                logging.info("execution_id=%s event=%s", *result)
                if result[1] in (
                    "fixture.claimed",
                    "codex.claimed",
                    "local.claimed",
                    "cleanup",
                ):
                    process_isolated(result[0], result[1] != "cleanup")
        except SQLAlchemyError:
            logging.warning("event=worker.database_error")
            time.sleep(2)
        time.sleep(0.5)


if __name__ == "__main__":
    main()
