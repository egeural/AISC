import hashlib
import json
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import lazyload

from app.api.dependencies import DB, csrf_token, require_local_write
from app.employees import Employee, Input
from app.executions import Control, Execution, OfflineUsage, control, local_count
from app.project_files import patch_text, validate
from app.projects import Project, ProjectFiles
from app.runtimes import REVIEWABLE
from app.tasks import Task, eligible_member
from app.terminal import Handoff

router = APIRouter(
    prefix="/api/v1", tags=["Workspace"], dependencies=[Depends(require_local_write)]
)


class Decision(Input):
    decision: Literal["accept", "revise"]
    note: str = Field(default="", max_length=600)
    checks: list[int] = Field(default_factory=list, max_length=30)
    assignments: list[UUID] = Field(default_factory=list, max_length=5)


def expand(db, task, run, assignees):
    steps = json.loads(run.artifact.content)
    if len(steps) != len(assignees):
        raise HTTPException(422, "Assign every step.")
    if db.scalar(select(Task.id).where(Task.depends_on == task.id)):
        raise HTTPException(
            409, "This task already has successors. Build its component directly."
        )
    predecessor = task.id
    for step, eid in zip(steps, assignees, strict=True):
        if not eligible_member(db, task.project_id, eid):
            raise HTTPException(409, "Assign active project members.")
        child = Task(
            project_id=task.project_id,
            employee_id=eid,
            title=step[:160],
            description=f"{step}\n\nOverall goal: {task.description}"[:8000],
            acceptance_criteria=task.acceptance_criteria
            if step == steps[-1]
            else [step],
            depends_on=predecessor,
            status="pending",
        )
        db.add(child)
        db.flush()
        predecessor = child.id


@router.post("/executions/{eid}/review")
def review(eid: UUID, data: Decision, db: DB):
    with db.begin():
        tid = db.scalar(select(Execution.task_id).where(Execution.id == eid))
        if not tid:
            raise HTTPException(404, "Unknown attempt.")
        task = db.get(Task, tid, with_for_update=True)
        run = db.get(Execution, eid, with_for_update=True)
        if (
            task.status != "pending"
            or run.snapshot["runtime"] not in REVIEWABLE
            or run.status != "succeeded"
            or run.review
            or not run.artifact
            or task.version != run.request_version + 1
        ):
            raise HTTPException(409, "Refresh and select a pending result.")
        if (
            hashlib.sha256(run.artifact.content.encode()).hexdigest()
            != run.artifact.sha256
        ):
            raise HTTPException(409, "Artifact integrity check failed.")
        if data.decision == "accept":
            if sorted(data.checks) != list(range(len(task.acceptance_criteria))):
                raise HTTPException(422, "Confirm each criterion.")
            if run.snapshot["runtime"] == "local-plan":
                expand(db, task, run, data.assignments)
            if run.snapshot["runtime"] == "local-project":
                row = db.get(ProjectFiles, task.project_id, with_for_update=True)
                if not row or row.revision != run.snapshot["copy"]["revision"]:
                    raise HTTPException(
                        409,
                        "Project changed. Request changes and rerun.",
                    )
                updates = json.loads(run.artifact.content)
                if set(updates) - set(run.snapshot["copy"]["targets"]):
                    raise HTTPException(409, "Unapproved paths.")
                try:
                    validate(row.files | updates)
                except ValueError:
                    raise HTTPException(409, "Project exceeds import limits.") from None
                row.files = row.files | updates
                row.revision += 1
            task.status = (
                "planned" if run.snapshot["runtime"] == "local-plan" else "completed"
            )
        elif not data.note:
            raise HTTPException(422, "Provide revision instructions.")
        run.review = data.model_dump(mode="json") | {
            "at": db.scalar(select(func.now())).isoformat()
        }
        run.record(
            "review." + data.decision,
            "Accepted by founder."
            if data.decision == "accept"
            else "Founder requested changes.",
        )
        task.version += 1
        return run.review


class Limit(Input):
    daily_limit: int = Field(ge=0, le=500, strict=True)
    previous: int = Field(ge=0, le=500, strict=True)


@router.put("/workspace")
def settings(data: Limit, db: DB):
    with db.begin():
        switch = control(db)
        if switch.daily_limit != data.previous:
            raise HTTPException(409, "Limit changed. Refresh.")
        switch.daily_limit = data.daily_limit
        return {"daily_limit": switch.daily_limit}


def terminal_activity(db: DB, project_id: UUID | None = None):
    query = (
        select(Handoff, Task, Project.name)
        .join(Task, Task.id == Handoff.task_id)
        .join(Project, Project.id == Task.project_id)
        .where(Handoff.status.in_(("approved", "completed", "revise")))
    )
    if project_id is not None:
        query = query.where(Task.project_id == project_id)
    else:
        # List at most one actionable review per task, even across multiple CLIs.
        query = query.ext(distinct_on(Handoff.task_id)).order_by(
            Handoff.task_id, Handoff.updated_at.desc()
        )
    for row, task, name in db.execute(query):
        current = task.status == "pending" and task.version == row.task_version
        if row.status == "approved" and not current and project_id is None:
            continue
        yield {
            "id": row.id,
            "task": task.id,
            "title": task.title,
            "project": name,
            "project_id": task.project_id,
            "employee": row.employee,
            "status": "review" if current and row.status == "approved" else row.status,
            "at": row.updated_at,
            "runtime": row.provider + " · Terminal",
            "file": None,
        }


@router.get("/workspace")
def summary(db: DB, response: Response):
    response.headers["X-AISC-CSRF"] = csrf_token
    response.headers["Cache-Control"] = "no-store"
    rows = db.execute(select(Task.status, func.count()).group_by(Task.status))
    counts = dict(rows.all())
    latest = (
        select(Execution.id)
        .ext(distinct_on(Execution.task_id))
        .order_by(Execution.task_id, Execution.attempt.desc())
    )
    recent = (
        select(Execution, Task, Project.name)
        .options(lazyload("*"))
        .join(Task, Task.id == Execution.task_id)
        .join(Project, Project.id == Task.project_id)
        .order_by(Execution.created_at.desc())
    )
    activity = []
    pending = failed = 0
    for run, task, name in db.execute(recent.where(Execution.id.in_(latest))):
        state = run.status
        if task.status == "pending":
            if state in ("failed", "timed_out", "interrupted"):
                failed += 1
            if (
                run.snapshot["runtime"] in REVIEWABLE
                and state == "succeeded"
                and not run.review
            ):
                state = "review"
                pending += 1
        if len(activity) < 8 or state == "review":
            activity.append(
                {
                    "id": run.id,
                    "task": task.id,
                    "title": task.title,
                    "project": name,
                    "project_id": task.project_id,
                    "employee": run.snapshot["employee"]["name"],
                    "status": run.review["decision"] if run.review else state,
                    "at": run.created_at,
                    "runtime": run.snapshot["runtime"],
                }
            )
    for item in terminal_activity(db):
        if item["status"] == "review":
            pending += 1
        activity.append(item)
    activity.sort(key=lambda item: item["at"], reverse=True)
    activity = [
        item for i, item in enumerate(activity) if i < 8 or item["status"] == "review"
    ]
    return {
        "employees": db.scalar(
            select(func.count())
            .select_from(Employee)
            .where(Employee.status == "active")
        ),
        "projects": db.scalar(select(func.count()).select_from(Project)),
        "pending": counts.get("pending", 0),
        "completed": counts.get("completed", 0),
        "failed": failed,
        "reviews": pending,
        "activity": activity,
        "running": db.scalar(
            select(func.count())
            .select_from(Execution)
            .where(Execution.status.in_(("running", "stopping")))
        ),
        "queued": db.scalar(
            select(func.count())
            .select_from(Execution)
            .where(Execution.status == "queued")
        ),
        "synthetic": db.scalar(
            select(func.sum(OfflineUsage.reserved)).where(
                OfflineUsage.state == "recorded"
            )
        )
        or 0,
        "today": local_count(db),
        "daily_limit": db.get(Control, 1).daily_limit,
    }


@router.get("/projects/{pid}/activity")
def project_activity(pid: UUID, db: DB, response: Response):
    response.headers["Cache-Control"] = "no-store"
    query = (
        select(Execution, Task.title)
        .options(lazyload(Execution.events), lazyload(Execution.usage))
        .join(Task, Task.id == Execution.task_id)
        .where(Task.project_id == pid)
        .order_by(Execution.created_at.desc())
    )
    entries = [
        {
            "id": run.id,
            "task": run.task_id,
            "title": title,
            "at": run.created_at,
            "runtime": run.snapshot["runtime"],
            "employee": run.snapshot["employee"]["name"],
            "status": run.review["decision"] if run.review else run.status,
            "file": {"name": run.artifact.filename, "id": run.artifact.id}
            if run.artifact
            else None,
        }
        for run, title in db.execute(query)
    ]
    entries.extend(terminal_activity(db, pid))
    return sorted(entries, key=lambda item: item["at"], reverse=True)


@router.get("/executions/{eid}/patch")
def patch(eid: UUID, db: DB):
    from difflib import unified_diff

    run = db.get(Execution, eid)
    if (
        not run
        or not run.artifact
        or run.snapshot["runtime"] not in ("local-coder", "local-project")
    ):
        raise HTTPException(404, "No component.")
    if hashlib.sha256(run.artifact.content.encode()).hexdigest() != run.artifact.sha256:
        raise HTTPException(409, "Artifact integrity check failed.")
    if run.snapshot["runtime"] == "local-project":
        return Response(
            patch_text(
                run.snapshot["copy"]["before"], json.loads(run.artifact.content)
            ),
            media_type="text/plain",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": 'attachment; filename="changes.patch"',
                "X-Content-Type-Options": "nosniff",
            },
        )
    base = run.snapshot.get("base", "")
    if run.snapshot.get("base_is_plan"):
        base = ""
    before = base.splitlines(keepends=True)
    after = run.artifact.content.splitlines(keepends=True)
    diff = unified_diff(
        before,
        after,
        fromfile="a/Component.tsx" if base else "/dev/null",
        tofile="b/Component.tsx",
    )
    content = "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
        for line in diff
    )
    return Response(
        content,
        media_type="text/plain",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Content-Disposition": 'attachment; filename="Component.patch"',
        },
    )
