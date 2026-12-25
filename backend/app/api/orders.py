"""Order placement, listing, tracking, and cancellation REST endpoints."""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db import get_db
from app.models import User
from app.schemas import CancelOrderRequest, OrderResponse, PlaceOrderRequest
from app.services import commerce_service

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("", response_model=list[OrderResponse])
def list_my_orders(
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrderResponse]:
    return commerce_service.list_orders(db, user, limit=limit)


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def place_new_order(
    req: PlaceOrderRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    return commerce_service.place_order(
        db,
        user,
        confirmation_id=req.confirmation_id,
        confirm_high_value=req.confirm_high_value,
        notes=req.notes,
    )


@router.get("/{order_id}", response_model=OrderResponse)
def get_order(
    order_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    return commerce_service.track_order(db, user, order_id=order_id)


@router.post("/{order_id}/cancel", response_model=OrderResponse)
def cancel_my_order(
    order_id: str,
    req: CancelOrderRequest | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    reason = req.reason if req else None
    return commerce_service.cancel_order(db, user, order_id=order_id, reason=reason)
