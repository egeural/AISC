from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import Field, field_validator
from sqlalchemy import ARRAY, DateTime, ForeignKey, String, Text, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.employees import Base, Employee, Input
from app.projects import Project, assignments


class Task(Base):
    __tablename__ = "tasks"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"), index=True)
    employee_id: Mapped[UUID] = mapped_column(ForeignKey("employees.id"))
    depends_on: Mapped[UUID | None] = mapped_column(ForeignKey("tasks.id"))
    source: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(String(8000))
    acceptance_criteria: Mapped[list[str]] = mapped_column(ARRAY(String(500)))
    status: Mapped[str] = mapped_column(String(12), default="draft")
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now(), onupdate=func.now()
    )


class TaskFields(Input):
    employee_id: UUID
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=8000)
    acceptance_criteria: list[Annotated[str, Field(min_length=1, max_length=500)]] = (
        Field(min_length=1, max_length=30)
    )

    @field_validator("acceptance_criteria")
    @classmethod
    def single_lines(cls, values: list[str]) -> list[str]:
        if any(any(char in value for char in "\x00\r\n") for value in values):
            raise ValueError("Provide one check per line")
        return values


class CreateTask(TaskFields):
    depends_on: UUID | None = None
    source: str | None = Field(default=None, max_length=4000)
    project_id: UUID
    status: Literal["draft", "pending"] = "draft"


class Revision(Input):
    version: int = Field(strict=True, ge=1)


class EditDraft(TaskFields, Revision):
    pass


class TaskView(TaskFields):
    depends_on: UUID | None
    has_source: bool
    has_terminal: bool
    latest_attempt: str | None
    local_enabled: bool
    id: UUID
    project_id: UUID
    project_name: str
    employee_name: str
    offline_token_limit: int
    eligible: bool
    status: Literal[
        "draft", "pending", "cancelling", "cancelled", "completed", "planned"
    ]
    version: int
    created_at: datetime
    updated_at: datetime


def task_query():
    from app.executions import Execution
    from app.terminal import Handoff

    # Keep tasks visible even when the original assignment no longer exists.
    return (
        select(
            *[c for c in Task.__table__.c if c.name != "source"],
            Task.source.is_not(None).label("has_source"),
            select(Handoff.id)
            .where(Handoff.task_id == Task.id)
            .exists()
            .label("has_terminal"),
            select(Execution.status)
            .where(Execution.task_id == Task.id)
            .order_by(Execution.attempt.desc())
            .limit(1)
            .scalar_subquery()
            .label("latest_attempt"),
            Employee.local_enabled,
            Project.name.label("project_name"),
            Employee.name.label("employee_name"),
            Employee.offline_token_limit,
            (
                (Employee.status == "active") & assignments.c.employee_id.is_not(None)
            ).label("eligible"),
        )
        .join(Project, Project.id == Task.project_id)
        .join(Employee, Employee.id == Task.employee_id)
        .outerjoin(
            assignments,
            (assignments.c.project_id == Task.project_id)
            & (assignments.c.employee_id == Task.employee_id),
        )
    )


def eligible_member(db: Session, project_id: UUID, employee_id: UUID) -> bool:
    # Match project editing's lock order and check membership after the project lock.
    project = db.scalar(
        select(Project.id).where(Project.id == project_id).with_for_update()
    )
    if project is None:
        return False
    query = (
        select(Employee.id)
        .join(assignments)
        .where(
            assignments.c.project_id == project_id,
            Employee.id == employee_id,
            Employee.status == "active",
        )
        .with_for_update(of=Employee)
    )
    return db.scalar(query) is not None
