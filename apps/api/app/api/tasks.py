from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response

from app.api.dependencies import DB, csrf_token, require_local_write
from app.executions import cancel_active
from app.tasks import (
    CreateTask,
    EditDraft,
    Revision,
    Task,
    TaskView,
    eligible_member,
    task_query,
)

router = APIRouter(
    prefix="/api/v1/tasks", tags=["Tasks"], dependencies=[Depends(require_local_write)]
)


@router.get("")
def tasks(db: DB, response: Response, project_id: UUID | None = None) -> list[TaskView]:
    response.headers["X-AISC-CSRF"] = csrf_token
    response.headers["Cache-Control"] = "no-store"
    query = task_query().order_by(Task.created_at.desc(), Task.id)
    if project_id is not None:
        query = query.where(Task.project_id == project_id)
    return [TaskView.model_validate(row) for row in db.execute(query).mappings()]


@router.get("/{task_id}")
def detail(task_id: UUID, db: DB) -> TaskView:
    row = db.execute(task_query().where(Task.id == task_id)).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Task not found.")
    return TaskView.model_validate(row)


def save(db: DB, task: Task) -> TaskView:
    with db.no_autoflush:
        if task.status not in ("cancelling", "cancelled") and not eligible_member(
            db, task.project_id, task.employee_id
        ):
            raise HTTPException(409, "Choose an active member of this project.")
    db.add(task)
    db.flush()
    return detail(task.id, db)


def lock_task(db: DB, task_id: UUID, version: int) -> Task:
    task = db.get(Task, task_id, with_for_update=True)
    if task is None:
        raise HTTPException(404, "Task not found.")
    if task.version != version:
        raise HTTPException(409, "Task changed. Refresh before continuing.")
    task.version += 1
    return task


@router.post("", status_code=201)
def create(data: CreateTask, db: DB) -> TaskView:
    with db.begin():
        if data.depends_on:
            parent = db.get(Task, data.depends_on, with_for_update=True)
            if (
                not parent
                or parent.project_id != data.project_id
                or parent.status in ("cancelled", "cancelling", "planned")
                or data.source is not None
            ):
                raise HTTPException(
                    409,
                    "Choose a project predecessor or import one file.",
                )
        return save(db, Task(**data.model_dump()))


@router.put("/{task_id}")
def edit(task_id: UUID, data: EditDraft, db: DB) -> TaskView:
    with db.begin():
        task = lock_task(db, task_id, data.version)
        if task.status != "draft":
            raise HTTPException(409, "Only drafts can be edited.")
        for key, value in data.model_dump(exclude={"version"}).items():
            setattr(task, key, value)
        return save(db, task)


@router.post("/{task_id}/{action}")
def transition(
    task_id: UUID, action: Literal["submit", "cancel"], data: Revision, db: DB
) -> TaskView:
    with db.begin():
        task = lock_task(db, task_id, data.version)
        allowed = {"draft": {"submit", "cancel"}, "pending": {"cancel"}}
        if action not in allowed.get(task.status, set()):
            raise HTTPException(409, "This task cannot make that transition.")
        task.status = "pending" if action == "submit" else "cancelled"
        if task.status == "cancelled" and cancel_active(db, task.id):
            task.status = "cancelling"
        return save(db, task)
