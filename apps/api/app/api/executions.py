from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select

from app.api.dependencies import DB, require_local_write
from app.executions import Conflict, Execution, ExecutionView, enqueue
from app.tasks import Revision, Task

router = APIRouter(
    prefix="/api/v1", tags=["Simulations"], dependencies=[Depends(require_local_write)]
)


@router.post("/tasks/{task_id}/executions", status_code=202)
def start(task_id: UUID, data: Revision, db: DB) -> ExecutionView:
    with db.begin():
        task = db.get(Task, task_id, with_for_update=True)
        if task is None:
            raise HTTPException(404, "Task not found.")
        try:
            return ExecutionView.from_run(enqueue(db, task, data.version))
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc


@router.get("/tasks/{task_id}/executions")
def history(task_id: UUID, db: DB, response: Response) -> list[ExecutionView]:
    response.headers["Cache-Control"] = "no-store"
    if db.get(Task, task_id) is None:
        raise HTTPException(404, "Task not found.")
    query = (
        select(Execution)
        .where(Execution.task_id == task_id)
        .order_by(Execution.attempt.desc())
    )
    return [ExecutionView.from_run(run) for run in db.scalars(query)]


@router.get("/executions/{execution_id}")
def detail(execution_id: UUID, db: DB) -> ExecutionView:
    run = db.get(Execution, execution_id)
    if run is None:
        raise HTTPException(404, "Execution not found.")
    return ExecutionView.from_run(run)
