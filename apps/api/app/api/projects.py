from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select

from app.api.dependencies import DB, csrf_token, require_local_write
from app.projects import (
    InvalidTeam,
    Project,
    ProjectInput,
    ProjectView,
    ReplaceProject,
    apply_project,
)

router = APIRouter(
    prefix="/api/v1/projects",
    tags=["Projects"],
    dependencies=[Depends(require_local_write)],
)


@router.get("")
def projects(db: DB, response: Response) -> list[ProjectView]:
    response.headers["X-AISC-CSRF"] = csrf_token
    response.headers["Cache-Control"] = "no-store"
    query = select(Project).order_by(Project.created_at.desc(), Project.id)
    return [ProjectView.model_validate(row) for row in db.scalars(query)]


@router.get("/{project_id}")
def detail(project_id: UUID, db: DB) -> ProjectView:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, "Project not found.")
    return ProjectView.model_validate(project)


def save(db: DB, project: Project, data: ProjectInput) -> ProjectView:
    try:
        apply_project(db, project, data)
    except InvalidTeam as error:
        raise HTTPException(409, "Only active employees can join a project.") from error
    return ProjectView.model_validate(project)


@router.post("", status_code=201)
def create(data: ProjectInput, db: DB) -> ProjectView:
    with db.begin():
        return save(db, Project(), data)


@router.put("/{project_id}")
def replace(project_id: UUID, data: ReplaceProject, db: DB) -> ProjectView:
    with db.begin():
        project = db.get(Project, project_id, with_for_update=True)
        if project is None:
            raise HTTPException(404, "Project not found.")
        if project.version != data.version:
            raise HTTPException(409, "Project changed. Reload before editing.")
        project.version += 1
        return save(db, project, data)
