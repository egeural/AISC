"""Run with python -m app.worker. Keep Docker I/O outside database transactions."""

import logging
import time
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import engine
from app.executions import ACTIVE, Artifact, Execution
from app.fake_runtime import steps
from app.isolation import FILENAME, IsolationError, checksum, generate
from app.tasks import Task, eligible_member

# A database-scoped lock serializes the single local slot, only during a step.
SCHEDULER_LOCK = 0x41495343


def advance(db: Session, run: Execution, task: Task):
    if task.status != "pending" or not eligible_member(
        db, task.project_id, task.employee_id
    ):
        run.finish("failed", "The assignment is no longer eligible.")
        return
    if run.snapshot["runtime"] == "fixture-v1":
        if run.status == "running":
            run.finish(
                "failed", "The fixture worker did not report completion in time."
            )
            return
        run.status = "running"
        run.started_at = func.now()
        # Other workers must not start a second container during this claim.
        run.next_step_at = func.now() + timedelta(seconds=45)
        run.record("fixture.claimed", "Starting a restricted Docker workspace.")
        return
    # The queue event is first. Committed events are the fake runtime checkpoint.
    kind, message = steps(run.snapshot)[len(run.events) - 1]
    if kind == "execution.succeeded":
        run.finish("succeeded", message)
        return
    if run.status == "queued":
        run.status = "running"
        run.started_at = func.now()
    run.record(kind, message)
    run.next_step_at = func.now() + timedelta(seconds=2)


def tick(db: Session):
    if not db.scalar(select(func.pg_try_advisory_xact_lock(SCHEDULER_LOCK))):
        return None
    # A running attempt retains its slot even while waiting for the next step.
    candidate = db.execute(
        select(Execution.id, Execution.task_id, Execution.next_step_at <= func.now())
        .where(Execution.status.in_(ACTIVE))
        .order_by(
            (Execution.status == "running").desc(), Execution.created_at, Execution.id
        )
        .limit(1)
    ).first()
    if not candidate or not candidate[2]:
        return None
    # Same lock order as cancellation. Recheck after waiting for the task.
    task = db.get(Task, candidate.task_id, with_for_update=True)
    run = db.get(Execution, candidate.id, with_for_update=True)
    if run.status not in ACTIVE:
        return None
    advance(db, run, task)
    return run.id, run.events[-1].kind


def complete(db: Session, execution_id, output: bytes | None, error: str | None):
    task_id = db.scalar(select(Execution.task_id).where(Execution.id == execution_id))
    task = db.get(Task, task_id, with_for_update=True)
    run = db.get(Execution, execution_id, with_for_update=True)
    if run.status != "running" or run.snapshot["runtime"] != "fixture-v1":
        return
    if error or output is None:
        run.finish("failed", error or "No fixture output.")
        return
    if task.status != "pending" or not eligible_member(
        db, task.project_id, task.employee_id
    ):
        run.finish("failed", "Assignment changed. Output discarded.")
        return
    run.record("workspace.cleaned", "Container exited and temporary workspace removed.")
    run.artifact = Artifact(
        filename=FILENAME,
        size_bytes=len(output),
        sha256=checksum(output),
        content=output.decode(),
    )
    run.record("artifact.created", "Verified and saved WorkoutSummary.tsx.")
    run.finish("succeeded", "Fixture generated. Task acceptance checks were not run.")


def run_fixture(execution_id):
    output = None
    error = None
    try:
        output = generate(execution_id)
    except IsolationError as exc:
        error = str(exc)
    with Session(engine) as db, db.begin():
        complete(db, execution_id, output, error)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    while True:
        try:
            with Session(engine) as db, db.begin():
                result = tick(db)
            if result:
                logging.info("execution_id=%s event=%s", *result)
                if result[1] == "fixture.claimed":
                    run_fixture(result[0])
        except SQLAlchemyError:
            logging.warning("event=worker.database_error")
            time.sleep(2)
        time.sleep(0.5)


if __name__ == "__main__":
    main()
