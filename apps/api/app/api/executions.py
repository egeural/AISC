import hashlib
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app import terminal
from app.api.dependencies import DB, require_local_write
from app.executions import (
    ACTIVE,
    Artifact,
    Conflict,
    Control,
    Execution,
    ExecutionView,
    control,
    enqueue,
    stop,
)
from app.runtimes import RuntimeName
from app.tasks import Revision, Task

router = APIRouter(
    prefix="/api/v1", tags=["Executions"], dependencies=[Depends(require_local_write)]
)


class StartRequest(Revision):
    targets: list[str] = Field(default_factory=list, max_length=5)
    revision: int | None = Field(default=None, strict=True, ge=1)
    runtime: RuntimeName = "fake-v1"


@router.post("/tasks/{task_id}/executions", status_code=202)
def start(task_id: UUID, data: StartRequest, db: DB) -> ExecutionView:
    with db.begin():
        if control(db).paused:
            raise HTTPException(409, "Emergency stop is active.")
        task = db.get(Task, task_id, with_for_update=True)
        if task is None:
            raise HTTPException(404, "Task not found.")
        try:
            return ExecutionView.from_run(
                enqueue(
                    db, task, data.version, data.runtime, data.targets, data.revision
                )
            )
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


class ControlView(BaseModel):
    paused: bool
    heartbeat_at: datetime | None
    online: bool
    stopping: int


def state(db: DB, switch: Control) -> ControlView:
    now = db.scalar(select(func.clock_timestamp()))
    return ControlView(
        paused=switch.paused,
        heartbeat_at=switch.heartbeat_at,
        online=bool(
            switch.heartbeat_at and now - switch.heartbeat_at < timedelta(seconds=10)
        ),
        stopping=db.scalar(
            select(func.count())
            .select_from(Execution)
            .where(Execution.status == "stopping")
        ),
    )


@router.get("/execution-control")
def read_control(db: DB) -> ControlView:
    return state(db, db.get(Control, 1))


@router.post("/execution-control/{action}")
def change_control(action: Literal["stop", "resume"], db: DB) -> ControlView:
    with db.begin():
        switch = control(db)
        switch.paused = action == "stop"
        if switch.paused:
            for run in db.scalars(
                select(Execution)
                .where(Execution.status.in_(ACTIVE))
                .order_by(Execution.id)
                .with_for_update()
            ):
                stop(run, "emergency")
        elif state(db, switch).stopping:
            raise HTTPException(409, "Wait for confirmed cleanup before resuming.")
        db.flush()
        return state(db, switch)


@router.post("/executions/{execution_id}/cancel")
def cancel(execution_id: UUID, db: DB) -> ExecutionView:
    with db.begin():
        run = db.get(Execution, execution_id, with_for_update=True)
        if run is None:
            raise HTTPException(404, "Execution not found.")
        if run.status not in (*ACTIVE, "cancelled"):
            raise HTTPException(409, "Execution already finished.")
        stop(run, "cancelled")
        db.flush()
        return ExecutionView.from_run(run)


@router.post("/tasks/{task_id}/terminal", status_code=202)
def terminal_handoff(task_id: UUID, data: terminal.Request, db: DB):
    try:
        with db.begin():
            preview = terminal.verify(db, task_id, data)
            row = terminal.Handoff(
                task_id=task_id,
                task_version=data.version,
                provider=data.provider,
                employee=preview["employee"],
            )
            db.add(row)
            db.flush()
            hid = row.id
        try:
            terminal.launch(task_id, data, preview, hid)
        except Conflict:
            terminal.close_waiting(hid, "blocked")
            raise
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"status": "awaiting_terminal_approval"}


@router.get("/tasks/{task_id}/terminal")
def terminal_history(task_id: UUID, db: DB):
    return list(terminal.history(db, task_id))


@router.post("/tasks/{task_id}/terminal/{handoff_id}/review")
def terminal_review(task_id: UUID, handoff_id: UUID, data: terminal.Outcome, db: DB):
    try:
        with db.begin():
            terminal.review(db, task_id, handoff_id, data)
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"status": data.decision}
