"""Cart and order preview REST endpoints (authenticated, per-user isolated)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db import get_db
from app.models import User
from app.schemas import (
    AddToCartRequest,
    CartResponse,
    OrderPreviewResponse,
    PreviewOrderRequest,
    UpdateCartItemRequest,
)
from app.services import commerce_service

router = APIRouter(prefix="/cart", tags=["cart"])


@router.get("", response_model=CartResponse)
def get_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> CartResponse:
    return commerce_service.view_cart(db, user)


@router.post("/items", response_model=CartResponse)
def add_item(
    req: AddToCartRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return commerce_service.add_to_cart(
        db,
        user,
        dish_id=req.dish_id,
        quantity=req.quantity,
        replace_existing_restaurant=req.replace_existing_restaurant,
    )


@router.patch("/items/{dish_id}", response_model=CartResponse)
def update_item(
    dish_id: str,
    req: UpdateCartItemRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CartResponse:
    return commerce_service.update_cart_item(db, user, dish_id=dish_id, quantity=req.quantity)


@router.delete("", response_model=CartResponse)
def clear(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> CartResponse:
    return commerce_service.clear_cart(db, user)


@router.post("/preview", response_model=OrderPreviewResponse)
def preview(
    req: PreviewOrderRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    addr = req.delivery_address if req else None
    return commerce_service.preview_order(db, user, delivery_address=addr)
