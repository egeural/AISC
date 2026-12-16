from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from app.database import check_database

router = APIRouter(tags=["System"])


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    version: str


class Readiness(BaseModel):
    database: Literal["connected", "unavailable"]


@router.get("/health")
def health(request: Request) -> Health:
    return Health(version=request.app.version)


@router.get("/ready", responses={503: {"model": Readiness}})
def readiness(response: Response) -> Readiness:
    try:
        check_database()
    except SQLAlchemyError:
        response.status_code = 503
        return Readiness(database="unavailable")
    return Readiness(database="connected")
