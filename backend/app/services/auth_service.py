"""Authentication and user profile service."""

import uuid

from sqlalchemy.orm import Session

from app.models import User
from app.schemas import DomainError, UserLoginRequest, UserProfileUpdateRequest, UserRegisterRequest
from app.security import create_access_token, hash_password, verify_password
from app.seed import CITY_DEFAULT_COORDS
from app.services.guardrails import log_audit


def register_user(db: Session, req: UserRegisterRequest) -> tuple[User, str, int]:
    email_norm = req.email.strip().lower()
    if db.query(User).filter(User.email == email_norm).first() is not None:
        raise DomainError("EMAIL_EXISTS", "An account with this email already exists.", status_code=409)

    default_lat, default_lng = CITY_DEFAULT_COORDS.get(req.city, CITY_DEFAULT_COORDS["Bengaluru"])
    user = User(
        id=f"usr_{uuid.uuid4().hex}",
        email=email_norm,
        password_hash=hash_password(req.password),
        full_name=req.full_name.strip(),
        city=req.city.strip(),
        diet=req.diet,
        allergens=req.allergens,
        budget_inr=req.budget_inr,
        delivery_address=req.delivery_address.strip() or f"Central {req.city.strip()}",
        lat=req.lat if req.lat is not None else default_lat,
        lng=req.lng if req.lng is not None else default_lng,
    )
    db.add(user)
    log_audit(db, user.id, "USER_REGISTERED", {"email": user.email, "city": user.city, "diet": user.diet})
    db.commit()
    db.refresh(user)
    token, expires_in = create_access_token(user.id, user.email)
    return user, token, expires_in


def login_user(db: Session, req: UserLoginRequest) -> tuple[User, str, int]:
    email_norm = req.email.strip().lower()
    user = db.query(User).filter(User.email == email_norm).first()
    if user is None or not verify_password(req.password, user.password_hash):
        raise DomainError("INVALID_CREDENTIALS", "Invalid email or password.", status_code=401)
    token, expires_in = create_access_token(user.id, user.email)
    log_audit(db, user.id, "USER_LOGIN", {"email": user.email})
    db.commit()
    return user, token, expires_in


def get_user_by_id(db: Session, user_id: str) -> User:
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise DomainError("USER_NOT_FOUND", "Authenticated user no longer exists.", status_code=401)
    return user


def update_profile(db: Session, user: User, req: UserProfileUpdateRequest) -> User:
    if req.full_name is not None:
        user.full_name = req.full_name.strip()
    if req.city is not None:
        user.city = req.city.strip()
        if req.lat is None and req.lng is None and req.city in CITY_DEFAULT_COORDS:
            user.lat, user.lng = CITY_DEFAULT_COORDS[req.city]
    if req.diet is not None:
        user.diet = req.diet
    if req.allergens is not None:
        user.allergens = req.allergens
    if req.clear_budget:
        user.budget_inr = None
    elif req.budget_inr is not None:
        user.budget_inr = req.budget_inr
    if req.delivery_address is not None:
        user.delivery_address = req.delivery_address.strip()
    if req.lat is not None:
        user.lat = req.lat
    if req.lng is not None:
        user.lng = req.lng

    log_audit(
        db,
        user.id,
        "PROFILE_UPDATED",
        {"city": user.city, "diet": user.diet, "allergens": user.allergens, "budget_inr": user.budget_inr},
    )
    db.commit()
    db.refresh(user)
    return user
