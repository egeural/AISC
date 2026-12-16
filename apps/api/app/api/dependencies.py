import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import engine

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


def get_session():
    with Session(engine, expire_on_commit=False) as session:
        yield session


DB = Annotated[Session, Depends(get_session)]
