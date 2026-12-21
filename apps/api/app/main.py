from fastapi import FastAPI
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api.employees import router as employees
from app.api.executions import router as executions
from app.api.files import router as files
from app.api.health import router
from app.api.inspections import router as inspections
from app.api.projects import router as projects
from app.api.tasks import router as tasks
from app.api.workspace import router as workspace

app = FastAPI(title="AISC", version="0.1.0")
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
app.include_router(router)
app.include_router(employees)
app.include_router(projects)
app.include_router(executions)
app.include_router(inspections)
app.include_router(tasks)
app.include_router(workspace)
app.include_router(files)
