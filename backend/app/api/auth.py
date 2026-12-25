"""Authentication and user profile REST endpoints."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db import get_db
from app.models import User
from app.schemas import (
    AuthTokenResponse,
    UserLoginRequest,
    UserProfileResponse,
    UserProfileUpdateRequest,
    UserRegisterRequest,
)
from app.services.auth_service import login_user, register_user, update_profile

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(req: UserRegisterRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    user, token, expires_in = register_user(db, req)
    return AuthTokenResponse(
        access_token=token,
        expires_in_seconds=expires_in,
        user=UserProfileResponse.model_validate(user),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(req: UserLoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    user, token, expires_in = login_user(db, req)
    return AuthTokenResponse(
        access_token=token,
        expires_in_seconds=expires_in,
        user=UserProfileResponse.model_validate(user),
    )


@router.get("/me", response_model=UserProfileResponse)
def me(user: User = Depends(get_current_user)) -> UserProfileResponse:
    return UserProfileResponse.model_validate(user)


@router.patch("/me", response_model=UserProfileResponse)
def patch_me(
    req: UserProfileUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileResponse:
    updated = update_profile(db, user, req)
    return UserProfileResponse.model_validate(updated)
