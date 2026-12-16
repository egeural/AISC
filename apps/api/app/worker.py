"""Run with python -m app.worker. Each transaction advances one fake step."""

import logging
import time
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import engine
from app.executions import ACTIVE, Execution
from app.fake_runtime import steps
from app.tasks import Task, eligible_member

# A database-scoped lock serializes the single local slot, only during a step.
SCHEDULER_LOCK = 0x41495343


def advance(db: Session, run: Execution, task: Task):
    if task.status != "pending" or not eligible_member(
        db, task.project_id, task.employee_id
    ):
        run.finish("failed", "The assignment is no longer eligible.")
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


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    while True:
        try:
            with Session(engine) as db, db.begin():
                result = tick(db)
            if result:
                logging.info("execution_id=%s event=%s", *result)
        except SQLAlchemyError:
            logging.warning("event=worker.database_error")
            time.sleep(2)
        time.sleep(0.5)


if __name__ == "__main__":
    main()
