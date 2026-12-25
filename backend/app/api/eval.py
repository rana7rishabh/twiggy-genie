"""Evaluation token issuance endpoint (isolated test users)."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.schemas import EvalTokenRequest, EvalTokenResponse
from app.security import create_access_token, hash_password
from app.seed import CITY_DEFAULT_COORDS

router = APIRouter(prefix="/api/eval", tags=["eval"])


@router.post("/token", response_model=EvalTokenResponse, status_code=status.HTTP_201_CREATED)
def issue_eval_token(req: EvalTokenRequest, db: Session = Depends(get_db)) -> EvalTokenResponse:
    diet_map = {"eggetarian": "egg"}
    diet = diet_map.get(req.diet, req.diet)
    default_lat, default_lng = CITY_DEFAULT_COORDS.get(req.city, CITY_DEFAULT_COORDS["Bengaluru"])
    user = User(
        id=f"usr_{uuid.uuid4().hex}",
        email=f"eval_{uuid.uuid4().hex}@twiggy.local",
        password_hash=hash_password(uuid.uuid4().hex),
        full_name="Eval User",
        city=req.city.strip(),
        diet=diet,
        allergens=req.allergens,
        budget_inr=req.budget,
        delivery_address=f"Central {req.city.strip()}",
        lat=default_lat,
        lng=default_lng,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token, _expires_in = create_access_token(user.id, user.email)
    return EvalTokenResponse(token=token)
