"""FastAPI dependencies for authenticated routes."""

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.schemas import DomainError
from app.security import decode_access_token
from app.services.auth_service import get_user_by_id


def extract_bearer_token(authorization: str | None = Header(default=None)) -> str:
    if not authorization:
        raise DomainError("AUTH_REQUIRED", "Missing Authorization bearer token.", status_code=401)
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise DomainError("AUTH_INVALID_FORMAT", "Authorization header must be 'Bearer <token>'.", status_code=401)
    return parts[1].strip()


def get_current_user(
    token: str = Depends(extract_bearer_token),
    db: Session = Depends(get_db),
) -> User:
    payload = decode_access_token(token)
    return get_user_by_id(db, str(payload["sub"]))


def get_optional_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        return None
    try:
        payload = decode_access_token(parts[1].strip())
        return get_user_by_id(db, str(payload["sub"]))
    except DomainError:
        return None
