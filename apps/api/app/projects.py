from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Column, DateTime, ForeignKey, String, Table, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.employees import Base, Employee, Input, Status

assignments = Table(
    "project_employees",
    Base.metadata,
    Column("project_id", ForeignKey("projects.id"), primary_key=True),
    Column("employee_id", ForeignKey("employees.id"), primary_key=True),
    Column(
        "assigned_at",
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    ),
)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(120))
    objective: Mapped[str] = mapped_column(String(8000))
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now(), onupdate=func.now()
    )
    members: Mapped[list[Employee]] = relationship(
        secondary=assignments, lazy="selectin", order_by=(Employee.name, Employee.id)
    )


class ProjectInput(Input):
    name: str = Field(min_length=1, max_length=120)
    objective: str = Field(min_length=1, max_length=8000)
    employee_ids: list[UUID]

    @field_validator("employee_ids")
    @classmethod
    def unique_ids(cls, ids: list[UUID]) -> list[UUID]:
        if len(set(ids)) != len(ids):
            raise ValueError("Each employee may only be assigned once")
        return ids


class ReplaceProject(ProjectInput):
    version: int = Field(strict=True, ge=1)


class Member(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    role: str
    status: Status


class ProjectView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    objective: str
    version: int
    members: list[Member]
    created_at: datetime
    updated_at: datetime


class InvalidTeam(Exception):
    pass


def apply_project(db: Session, project: Project, data: ProjectInput) -> None:
    existing = {member.id for member in project.members}
    # Serialize with employee status changes. Lock shared rows in a stable order.
    query = (
        select(Employee)
        .where(Employee.id.in_(data.employee_ids))
        .order_by(Employee.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    members = list(db.scalars(query))
    if len(members) != len(data.employee_ids) or any(
        member.id not in existing and member.status != "active" for member in members
    ):
        raise InvalidTeam
    project.name = data.name
    project.objective = data.objective
    project.members = sorted(members, key=lambda member: (member.name, member.id))
    db.add(project)
    db.flush()


class ProjectFiles(Base):
    __tablename__ = "project_files"
    project_id: Mapped[UUID] = mapped_column(
        ForeignKey("projects.id"), primary_key=True
    )
    revision: Mapped[int]
    files: Mapped[dict] = mapped_column(JSONB, deferred=True)
    original: Mapped[dict] = mapped_column(JSONB, deferred=True)
