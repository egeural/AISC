import subprocess
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response

from app import inspection_source, inspections
from app.api.dependencies import DB, require_local_write
from app.executions import Conflict, ExecutionView
from app.tasks import Revision
from app.terminal import available_task

router = APIRouter(
    prefix="/api/v1/tasks/{tid}/inspection",
    tags=["Read-only inspections"],
    dependencies=[Depends(require_local_write)],
)


@contextmanager
def checked():
    try:
        yield
    except Conflict as exc:
        raise HTTPException(409, str(exc)) from None
    except (ValueError, OSError, subprocess.SubprocessError):
        raise HTTPException(
            409, "Choose the folder again. Check access, size and supported files."
        ) from None


@router.post("/folder")
def folder(tid: UUID, data: Revision, db: DB, response: Response):
    response.headers["Cache-Control"] = "no-store"
    with checked():
        with db.begin():
            available_task(db, tid, data.version)
        return inspection_source.select_folder(tid)


@router.post("/preview")
def preview(tid: UUID, data: inspections.Selection, db: DB, response: Response):
    response.headers["Cache-Control"] = "no-store"
    with checked(), db.begin():
        *_, prompt, digest = inspections.prepare(db, tid, data)
        return {"prompt": prompt, "digest": digest}


@router.post("/send", status_code=202)
def send(
    tid: UUID, data: inspections.Approval, db: DB, background: BackgroundTasks
) -> ExecutionView:
    with checked(), db.begin():
        run, args = inspections.admit(db, tid, data)
        view = ExecutionView.from_run(run)
    background.add_task(inspections.monitor, *args)
    return view
