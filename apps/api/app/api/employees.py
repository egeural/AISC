import secrets
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import engine
from app.employees import CreateEmployee, EditEmployee, Employee, EmployeeView

# Local, single-process CSRF protection. Never a substitute for remote authentication.
csrf_token = secrets.token_urlsafe(32)


def require_local_write(request: Request):
    if request.method == "GET":
        return
    origin = request.headers.get("origin")
    token = request.headers.get("x-aisc-csrf", "")
    if origin != "http://127.0.0.1:5173" or not secrets.compare_digest(
        token.encode(), csrf_token.encode()
    ):
        raise HTTPException(403, "Refresh the local dashboard before saving.")


router = APIRouter(
    prefix="/api/v1/employees",
    tags=["Employees"],
    dependencies=[Depends(require_local_write)],
)


def get_session():
    with Session(engine, expire_on_commit=False) as session:
        yield session


DB = Annotated[Session, Depends(get_session)]


@router.get("")
def directory(db: DB, response: Response) -> list[EmployeeView]:
    response.headers["X-AISC-CSRF"] = csrf_token
    response.headers["Cache-Control"] = "no-store"
    rows = db.scalars(
        select(Employee).order_by(Employee.created_at.desc(), Employee.id)
    )
    return [EmployeeView.model_validate(row) for row in rows]


@router.post("", status_code=201)
def create(profile: CreateEmployee, db: DB) -> EmployeeView:
    employee = Employee(**profile.model_dump())
    db.add(employee)
    db.commit()
    return EmployeeView.model_validate(employee)


@router.get("/{employee_id}")
def detail(employee_id: UUID, db: DB) -> EmployeeView:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(404, "Employee not found.")
    return EmployeeView.model_validate(employee)


@router.patch("/{employee_id}")
def update(employee_id: UUID, patch: EditEmployee, db: DB) -> EmployeeView:
    with db.begin():
        employee = db.get(Employee, employee_id, with_for_update=True)
        if employee is None:
            raise HTTPException(404, "Employee not found.")
        if employee.version != patch.version:
            raise HTTPException(409, "Employee changed. Reload before editing.")
        if employee.status == "archived" or employee.status == patch.status:
            raise HTTPException(409, "Invalid employee status transition.")
        for key, value in patch.model_dump(
            exclude_unset=True, exclude={"version"}
        ).items():
            setattr(employee, key, value)
        employee.version += 1
        db.flush()
        return EmployeeView.model_validate(employee)
