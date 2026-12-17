from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    local_enabled: Mapped[bool] = mapped_column(server_default="true")
    offline_token_limit: Mapped[int] = mapped_column(server_default="0")
    name: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(120))
    personality: Mapped[str] = mapped_column(String(2000))
    instructions: Mapped[str] = mapped_column(String(12000))
    status: Mapped[str] = mapped_column(String(12), default="active")
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now(), onupdate=func.now()
    )


Name = Annotated[str, Field(min_length=1, max_length=100)]
Role = Annotated[str, Field(min_length=1, max_length=120)]
Personality = Annotated[str, Field(max_length=2000)]
Instructions = Annotated[str, Field(min_length=1, max_length=12000)]
Status = Literal["active", "disabled", "archived"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="after")
    def validate_text(self):
        for value in vars(self).values():
            if isinstance(value, str) and "\x00" in value:
                raise ValueError("Null characters are unsupported")
        return self


OfflineLimit = Annotated[int, Field(strict=True, ge=0, le=1000000)]


class CreateEmployee(Input):
    local_enabled: bool = Field(default=True, strict=True)
    offline_token_limit: OfflineLimit = 0
    name: Name
    role: Role
    personality: Personality = ""
    instructions: Instructions


class EditEmployee(Input):
    local_enabled: bool | None = Field(default=None, strict=True)
    offline_token_limit: OfflineLimit | None = None
    version: int = Field(strict=True, ge=1)
    name: Name | None = None
    role: Role | None = None
    personality: Personality | None = None
    instructions: Instructions | None = None
    status: Status | None = None

    @model_validator(mode="after")
    def validate_patch(self):
        changes = self.model_fields_set - {"version"}
        if not changes or any(getattr(self, key) is None for key in changes):
            raise ValueError("Provide a non-null change")
        if "status" in changes and len(changes) > 1:
            raise ValueError("Change status separately from profile edits")
        return self


class EmployeeView(CreateEmployee):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    status: Status
    version: int
    created_at: datetime
    updated_at: datetime
