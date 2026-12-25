"""Commerce service: isolated carts, pricing, confirmation tokens, transactional order lifecycle.

Shared by both FastAPI REST API and MCP server. NEVER accepts caller-supplied user_id.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import timedelta

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import utcnow
from app.models import CartItem, ConfirmationToken, Dish, Order, OrderItem, Restaurant, User
from app.schemas import (
    CartItemView,
    CartResponse,
    DomainError,
    OrderItemResponse,
    OrderPreviewResponse,
    OrderResponse,
)
from app.services.catalog_service import estimate_eta_minutes
from app.services.guardrails import (
    check_budget_and_high_value,
    enforce_dish_guardrails,
    enforce_restaurant_open,
    log_audit,
    sanitize_delivery_address,
)

CANCELLABLE_STATUSES = {"PLACED", "CONFIRMED"}


def _compute_pricing(subtotal_inr: int) -> tuple[int, int, int]:
    settings = get_settings()
    if subtotal_inr <= 0:
        return 0, 0, 0
    delivery_fee = 0 if subtotal_inr >= settings.free_delivery_threshold_inr else settings.delivery_fee_inr
    tax = int(math.ceil(subtotal_inr * settings.tax_rate))
    total = subtotal_inr + delivery_fee + tax
    return delivery_fee, tax, total


def _compute_cart_hash(
    restaurant_id: str | None,
    items: list[CartItemView],
    delivery_address: str = "",
) -> str:
    canonical = {
        "restaurant_id": restaurant_id or "",
        "delivery_address": delivery_address.strip(),
        "items": sorted(
            [
                {
                    "dish_id": i.dish_id,
                    "qty": i.quantity,
                    "unit_price": i.unit_price_inr,
                }
                for i in items
            ],
            key=lambda x: x["dish_id"],
        ),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _load_cart_snapshot(db: Session, user: User, delivery_address: str | None = None) -> tuple[CartResponse, Restaurant | None, list[tuple[CartItem, Dish]]]:
    rows = (
        db.query(CartItem, Dish, Restaurant)
        .join(Dish, CartItem.dish_id == Dish.id)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(CartItem.user_id == user.id)
        .order_by(CartItem.id.asc())
        .all()
    )
    if not rows:
        addr = (delivery_address or user.delivery_address or "").strip()
        empty = CartResponse(
            restaurant_id=None,
            restaurant_name=None,
            restaurant_is_open=None,
            items=[],
            item_count=0,
            subtotal_inr=0,
            delivery_fee_inr=0,
            tax_inr=0,
            total_inr=0,
            eta_minutes=None,
            cart_hash=_compute_cart_hash(None, [], addr),
            warnings=[],
        )
        return empty, None, []

    restaurant = rows[0][2]
    items: list[CartItemView] = []
    pairs: list[tuple[CartItem, Dish]] = []
    max_prep = 0
    for ci, dish, _rest in rows:
        line_total = int(dish.price) * int(ci.quantity)
        max_prep = max(max_prep, int(dish.prep_minutes))
        items.append(
            CartItemView(
                dish_id=dish.id,
                dish_name=dish.name,
                restaurant_id=restaurant.id,
                restaurant_name=restaurant.name,
                veg_type=dish.veg_type,
                jain_friendly=bool(dish.jain_friendly),
                allergens=list(dish.allergens or []),
                unit_price_inr=int(dish.price),
                quantity=int(ci.quantity),
                line_total_inr=line_total,
                prep_minutes=int(dish.prep_minutes),
            )
        )
        pairs.append((ci, dish))

    subtotal = sum(i.line_total_inr for i in items)
    delivery_fee, tax, total = _compute_pricing(subtotal)
    _, eta = estimate_eta_minutes(max_prep, user.lat, user.lng, restaurant.lat, restaurant.lng)
    addr = (delivery_address or user.delivery_address or "").strip()
    _, _, warnings = check_budget_and_high_value(user, total)
    if not restaurant.is_open:
        warnings.insert(0, f"{restaurant.name} is currently closed and cannot accept orders.")

    cart = CartResponse(
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        restaurant_is_open=restaurant.is_open,
        items=items,
        item_count=sum(i.quantity for i in items),
        subtotal_inr=subtotal,
        delivery_fee_inr=delivery_fee,
        tax_inr=tax,
        total_inr=total,
        eta_minutes=eta,
        cart_hash=_compute_cart_hash(restaurant.id, items, addr),
        warnings=warnings,
    )
    return cart, restaurant, pairs


def view_cart(db: Session, user: User) -> CartResponse:
    cart, _, _ = _load_cart_snapshot(db, user)
    return cart


def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    replace_existing_restaurant: bool = False,
) -> CartResponse:
    if quantity < 1 or quantity > 50:
        raise DomainError("INVALID_QUANTITY", "Quantity must be between 1 and 50.", status_code=400)

    did = dish_id.strip().upper()
    row = (
        db.query(Dish, Restaurant)
        .join(Restaurant, Dish.restaurant_id == Restaurant.id)
        .filter(func.upper(Dish.id) == did)
        .first()
    )
    if row is None:
        raise DomainError("DISH_NOT_FOUND", f"Dish '{dish_id}' not found.", status_code=404)
    dish, restaurant = row

    # Backend-enforced guardrails BEFORE touching the cart
    enforce_restaurant_open(db, user, restaurant)
    enforce_dish_guardrails(db, user, dish)

    # Single-restaurant cart rule
    existing_items = (
        db.query(CartItem, Dish)
        .join(Dish, CartItem.dish_id == Dish.id)
        .filter(CartItem.user_id == user.id)
        .all()
    )
    if existing_items:
        existing_rest_id = existing_items[0][1].restaurant_id
        if existing_rest_id != restaurant.id:
            if not replace_existing_restaurant:
                raise DomainError(
                    "DIFFERENT_RESTAURANT",
                    f"Your cart already has items from {existing_rest_id}. Clear it or pass replace_existing_restaurant=true to switch to {restaurant.id}.",
                    status_code=409,
                    details={"current_restaurant_id": existing_rest_id, "new_restaurant_id": restaurant.id},
                )
            for ci, _ in existing_items:
                db.delete(ci)
            db.flush()

    existing_ci = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, CartItem.dish_id == dish.id)
        .first()
    )
    if existing_ci is not None:
        new_qty = existing_ci.quantity + quantity
        if new_qty > 50:
            raise DomainError("INVALID_QUANTITY", "Maximum 50 of the same dish per order.", status_code=400)
        existing_ci.quantity = new_qty
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=quantity))

    log_audit(
        db,
        user.id,
        "CART_ADD",
        {"dish_id": dish.id, "restaurant_id": restaurant.id, "quantity": quantity},
    )
    db.commit()
    return view_cart(db, user)


def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> CartResponse:
    if quantity < 0 or quantity > 50:
        raise DomainError("INVALID_QUANTITY", "Quantity must be between 0 and 50.", status_code=400)
    did = dish_id.strip().upper()
    ci = (
        db.query(CartItem)
        .filter(CartItem.user_id == user.id, func.upper(CartItem.dish_id) == did)
        .first()
    )
    if ci is None:
        raise DomainError("CART_ITEM_NOT_FOUND", f"Dish '{dish_id}' is not in your cart.", status_code=404)
    if quantity == 0:
        db.delete(ci)
    else:
        ci.quantity = quantity
    db.commit()
    return view_cart(db, user)


def clear_cart(db: Session, user: User) -> CartResponse:
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()
    return view_cart(db, user)


def preview_order(db: Session, user: User, delivery_address: str | None = None) -> OrderPreviewResponse:
    """Validate cart + guardrails and issue a single-use, cart-bound confirmation_id."""
    settings = get_settings()
    safe_address = sanitize_delivery_address(db, user, delivery_address)
    cart, restaurant, pairs = _load_cart_snapshot(db, user, delivery_address=safe_address)
    if not cart.items or restaurant is None:
        raise DomainError("EMPTY_CART", "Your cart is empty. Add dishes before previewing an order.", status_code=400)

    # Re-validate every item and restaurant status at preview time
    enforce_restaurant_open(db, user, restaurant)
    for _ci, dish in pairs:
        enforce_dish_guardrails(db, user, dish)

    requires_hv, budget_warning, warnings = check_budget_and_high_value(user, cart.total_inr)
    now = utcnow()
    expires_at = now + timedelta(seconds=settings.confirmation_token_ttl_seconds)
    confirmation_id = f"cnf_{uuid.uuid4().hex}"

    token = ConfirmationToken(
        id=confirmation_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        cart_hash=cart.cart_hash,
        delivery_address=safe_address,
        subtotal_inr=cart.subtotal_inr,
        delivery_fee_inr=cart.delivery_fee_inr,
        tax_inr=cart.tax_inr,
        total_inr=cart.total_inr,
        eta_minutes=cart.eta_minutes or 25,
        requires_high_value_confirm=requires_hv,
        budget_warning=budget_warning,
        expires_at=expires_at,
        used_at=None,
        created_at=now,
    )
    db.add(token)
    log_audit(
        db,
        user.id,
        "ORDER_PREVIEWED",
        {
            "confirmation_id": confirmation_id,
            "restaurant_id": restaurant.id,
            "total_inr": cart.total_inr,
            "requires_high_value_confirm": requires_hv,
            "budget_warning": budget_warning,
        },
    )
    db.commit()

    return OrderPreviewResponse(
        confirmation_id=confirmation_id,
        expires_at=expires_at,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        delivery_address=safe_address,
        items=cart.items,
        subtotal_inr=cart.subtotal_inr,
        delivery_fee_inr=cart.delivery_fee_inr,
        tax_inr=cart.tax_inr,
        total_inr=cart.total_inr,
        eta_minutes=cart.eta_minutes or 25,
        cart_hash=cart.cart_hash,
        requires_confirmation=True,
        requires_high_value_confirmation=requires_hv,
        high_value_threshold_inr=settings.high_value_order_threshold_inr,
        warnings=warnings,
    )


def _to_order_response(order: Order) -> OrderResponse:
    return OrderResponse(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant_name,
        status=order.status,
        delivery_address=order.delivery_address,
        subtotal_inr=order.subtotal_inr,
        delivery_fee_inr=order.delivery_fee_inr,
        tax_inr=order.tax_inr,
        total_inr=order.total_inr,
        eta_minutes=order.eta_minutes,
        confirmation_id=order.confirmation_id,
        notes=order.notes,
        status_history=list(order.status_history or []),
        items=[
            OrderItemResponse(
                dish_id=it.dish_id,
                dish_name=it.dish_name,
                veg_type=it.veg_type,
                allergens=list(it.allergens or []),
                unit_price_inr=it.unit_price_inr,
                quantity=it.quantity,
                line_total_inr=it.line_total_inr,
            )
            for it in order.items
        ],
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    confirm_high_value: bool = False,
    notes: str | None = None,
) -> OrderResponse:
    """Atomically validate confirmation_id + cart hash + guardrails and create an Order."""
    cid = confirmation_id.strip()
    if not cid:
        raise DomainError("CONFIRMATION_REQUIRED", "A valid confirmation_id from preview_order is required.", status_code=400)

    now = utcnow()
    # Fetch confirmation token (use row-level lock on PostgreSQL)
    q = db.query(ConfirmationToken).filter(ConfirmationToken.id == cid)
    if db.bind and db.bind.dialect.name != "sqlite":
        q = q.with_for_update()
    token = q.first()

    if token is None:
        raise DomainError("CONFIRMATION_NOT_FOUND", "Confirmation ID not found.", status_code=404)
    if token.user_id != user.id:
        log_audit(db, user.id, "SECURITY_CONFIRMATION_THEFT_ATTEMPT", {"confirmation_id": cid, "owner_id": token.user_id})
        db.commit()
        raise DomainError("CONFIRMATION_FORBIDDEN", "Confirmation ID does not belong to you.", status_code=403)
    if token.used_at is not None:
        raise DomainError("CONFIRMATION_ALREADY_USED", "This confirmation ID has already been used.", status_code=409)
    if token.expires_at < now:
        raise DomainError("CONFIRMATION_EXPIRED", "This confirmation ID has expired. Please preview your order again.", status_code=409)

    # Re-read cart and verify exact cart hash match
    cart, restaurant, pairs = _load_cart_snapshot(db, user, delivery_address=token.delivery_address)
    if not cart.items or restaurant is None:
        raise DomainError("EMPTY_CART", "Your cart is empty.", status_code=400)
    if cart.cart_hash != token.cart_hash or restaurant.id != token.restaurant_id:
        log_audit(db, user.id, "GUARDRAIL_CART_CHANGED", {"confirmation_id": cid})
        db.commit()
        raise DomainError(
            "CONFIRMATION_CART_MISMATCH",
            "Your cart changed after preview. Please call preview_order again to get a fresh confirmation_id.",
            status_code=409,
        )

    # Re-enforce ALL guardrails inside the order-placement transaction
    enforce_restaurant_open(db, user, restaurant)
    for _ci, dish in pairs:
        enforce_dish_guardrails(db, user, dish)

    requires_hv, _, _ = check_budget_and_high_value(user, cart.total_inr)
    if (requires_hv or token.requires_high_value_confirm) and not confirm_high_value:
        settings = get_settings()
        log_audit(
            db,
            user.id,
            "GUARDRAIL_HIGH_VALUE_BLOCK",
            {"confirmation_id": cid, "total_inr": cart.total_inr},
        )
        db.commit()
        raise DomainError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Order total ₹{cart.total_inr} exceeds ₹{settings.high_value_order_threshold_inr}. "
            "Ask the user to explicitly re-confirm, then retry with confirm_high_value=true.",
            status_code=409,
            details={"total_inr": cart.total_inr, "threshold_inr": settings.high_value_order_threshold_inr},
        )

    # Atomic single-use token claim (protects against race conditions on BOTH PostgreSQL and SQLite)
    claim_result = db.execute(
        update(ConfirmationToken)
        .where(
            ConfirmationToken.id == cid,
            ConfirmationToken.user_id == user.id,
            ConfirmationToken.used_at.is_(None),
            ConfirmationToken.expires_at >= now,
        )
        .values(used_at=now)
    )
    if claim_result.rowcount != 1:
        db.rollback()
        raise DomainError("CONFIRMATION_ALREADY_USED", "This confirmation ID could not be redeemed (already used or expired).", status_code=409)

    try:
        order_id = f"ord_{uuid.uuid4().hex[:16]}"
        order = Order(
            id=order_id,
            user_id=user.id,
            restaurant_id=restaurant.id,
            restaurant_name=restaurant.name,
            status="PLACED",
            delivery_address=token.delivery_address,
            subtotal_inr=cart.subtotal_inr,
            delivery_fee_inr=cart.delivery_fee_inr,
            tax_inr=cart.tax_inr,
            total_inr=cart.total_inr,
            eta_minutes=cart.eta_minutes or token.eta_minutes,
            confirmation_id=cid,
            notes=notes.strip() if notes and notes.strip() else None,
            status_history=[{"status": "PLACED", "at": now.isoformat() + "Z", "note": "Order placed successfully."}],
            created_at=now,
            updated_at=now,
        )
        db.add(order)
        db.flush()

        for item in cart.items:
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=item.dish_id,
                    dish_name=item.dish_name,
                    veg_type=item.veg_type,
                    allergens=list(item.allergens),
                    unit_price_inr=item.unit_price_inr,
                    quantity=item.quantity,
                    line_total_inr=item.line_total_inr,
                )
            )

        # Clear cart atomically inside the same transaction
        db.query(CartItem).filter(CartItem.user_id == user.id).delete()
        log_audit(
            db,
            user.id,
            "ORDER_PLACED",
            {"order_id": order.id, "restaurant_id": restaurant.id, "total_inr": order.total_inr, "confirmation_id": cid},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(order)
    return _to_order_response(order)


def list_orders(db: Session, user: User, limit: int = 20) -> list[OrderResponse]:
    orders = (
        db.query(Order)
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )
    return [_to_order_response(o) for o in orders]


def track_order(db: Session, user: User, order_id: str) -> OrderResponse:
    oid = order_id.strip()
    order = db.query(Order).filter(Order.id == oid).first()
    if order is None:
        raise DomainError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.", status_code=404)
    if order.user_id != user.id:
        log_audit(db, user.id, "SECURITY_ORDER_ISOLATION_ATTEMPT", {"order_id": oid, "owner_id": order.user_id})
        db.commit()
        raise DomainError("ORDER_FORBIDDEN", "You do not have permission to view this order.", status_code=403)
    return _to_order_response(order)


def cancel_order(db: Session, user: User, order_id: str, reason: str | None = None) -> OrderResponse:
    oid = order_id.strip()
    order = db.query(Order).filter(Order.id == oid).first()
    if order is None:
        raise DomainError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.", status_code=404)
    if order.user_id != user.id:
        log_audit(db, user.id, "SECURITY_CANCEL_ISOLATION_ATTEMPT", {"order_id": oid, "owner_id": order.user_id})
        db.commit()
        raise DomainError("ORDER_FORBIDDEN", "You do not have permission to cancel this order.", status_code=403)
    if order.status == "CANCELLED":
        raise DomainError("ORDER_ALREADY_CANCELLED", "Order is already cancelled.", status_code=409)
    if order.status not in CANCELLABLE_STATUSES:
        raise DomainError(
            "ORDER_NOT_CANCELLABLE",
            f"Orders in status '{order.status}' can no longer be cancelled.",
            status_code=409,
        )

    now = utcnow()
    history = list(order.status_history or [])
    note = f"Cancelled by user: {reason.strip()}" if reason and reason.strip() else "Cancelled by user."
    history.append({"status": "CANCELLED", "at": now.isoformat() + "Z", "note": note})
    order.status = "CANCELLED"
    order.status_history = history
    order.updated_at = now
    log_audit(db, user.id, "ORDER_CANCELLED", {"order_id": order.id, "reason": reason})
    db.commit()
    db.refresh(order)
    return _to_order_response(order)
