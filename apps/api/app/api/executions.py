import hashlib
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select

from app.api.dependencies import DB, require_local_write
from app.executions import Artifact, Conflict, Execution, ExecutionView, enqueue
from app.tasks import Revision, Task

router = APIRouter(
    prefix="/api/v1", tags=["Executions"], dependencies=[Depends(require_local_write)]
)


class StartRequest(Revision):
    runtime: Literal["fake-v1", "fixture-v1"] = "fake-v1"


@router.post("/tasks/{task_id}/executions", status_code=202)
def start(task_id: UUID, data: StartRequest, db: DB) -> ExecutionView:
    with db.begin():
        task = db.get(Task, task_id, with_for_update=True)
        if task is None:
            raise HTTPException(404, "Task not found.")
        try:
            return ExecutionView.from_run(enqueue(db, task, data.version, data.runtime))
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


@router.get("/artifacts/{artifact_id}/content", response_class=Response)
def content(artifact_id: UUID, db: DB) -> Response:
    artifact = db.get(Artifact, artifact_id)
    if artifact is None:
        raise HTTPException(404, "Artifact not found.")
    data = artifact.content.encode()
    if hashlib.sha256(data).hexdigest() != artifact.sha256:
        raise HTTPException(500, "Artifact integrity check failed.")
    return Response(
        data,
        media_type="text/plain",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "no-store",
        },
    )
