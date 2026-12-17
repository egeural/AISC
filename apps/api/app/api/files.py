from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field

from app.api.dependencies import DB, require_local_write
from app.project_files import patch_text, validate
from app.projects import Project, ProjectFiles

router = APIRouter(
    prefix="/api/v1/projects", dependencies=[Depends(require_local_write)]
)


class ImportFiles(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(strict=True, ge=0)
    files: dict[str, str] = Field(min_length=1, max_length=500)


def manifest(row):
    if not row:
        return {"revision": 0, "files": [], "modified": 0}
    return {
        "revision": row.revision,
        "files": [
            {"path": p, "bytes": len(body.encode())}
            for p, body in sorted(row.files.items())
        ],
        "modified": sum(body != row.original.get(p) for p, body in row.files.items()),
    }


@router.get("/{pid}/files")
def listing(pid: UUID, db: DB, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return manifest(db.get(ProjectFiles, pid))


@router.put("/{pid}/files")
def upload(pid: UUID, data: ImportFiles, db: DB):
    try:
        validate(data.files)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    with db.begin():
        if not db.get(Project, pid, with_for_update=True):
            raise HTTPException(404, "Unknown project.")
        row = db.get(ProjectFiles, pid, with_for_update=True)
        if (row.revision if row else 0) != data.revision:
            raise HTTPException(409, "Project copy changed. Refresh before replacing.")
        if not row:
            row = ProjectFiles(project_id=pid)
            db.add(row)
        row.original = row.files = data.files
        row.revision = data.revision + 1
        return manifest(row)


@router.get("/{pid}/files/patch")
def patch(pid: UUID, db: DB):
    row = db.get(ProjectFiles, pid)
    if not row:
        raise HTTPException(404, "Import a project first.")
    return Response(
        patch_text(row.original, row.files),
        media_type="text/plain",
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": 'attachment; filename="project.patch"',
        },
    )
