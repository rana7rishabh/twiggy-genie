"""Twiggy MCP Server using the official Python MCP SDK and Streamable HTTP.

Exposes all 8 mandatory authenticated tools over Streamable HTTP (/mcp):
- search_restaurants
- get_menu
- add_to_cart
- view_cart
- preview_order
- place_order
- track_order
- cancel_order

Security invariants:
- Bearer JWT authentication verified via RFC 6750 TokenVerifier middleware.
- NO tool accepts a caller-supplied user_id. Identity comes strictly from the verified JWT.
- All tools invoke the exact same service layer as the FastAPI REST API.
- Restaurant descriptions are sanitized and clearly marked untrusted.
"""

from __future__ import annotations

import json
from typing import Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl

from app.config import get_settings
from app.db import SessionLocal
from app.models import User
from app.schemas import DomainError
from app.security import decode_access_token
from app.services import catalog_service, commerce_service
from app.services.auth_service import get_user_by_id
from app.services.guardrails import wrap_untrusted_data


class TwiggyJWTTokenVerifier(TokenVerifier):
    """Validates Bearer JWT tokens against Twiggy's secret and active users table."""

    async def verify_token(self, token: str) -> AccessToken | None:
        if not token or not token.strip():
            return None
        try:
            payload = decode_access_token(token.strip())
            user_id = str(payload["sub"])
            with SessionLocal() as db:
                user = get_user_by_id(db, user_id)
            return AccessToken(
                token=token.strip(),
                client_id=user.id,
                scopes=["twiggy:order"],
                expires_at=int(payload["exp"]) if "exp" in payload else None,
            )
        except DomainError:
            return None
        except Exception:
            return None


def _get_verified_user_id() -> str:
    access_token = get_access_token()
    if access_token is None or not access_token.client_id:
        raise DomainError("AUTH_REQUIRED", "Valid Bearer token is required for MCP tool access.", status_code=401)
    return access_token.client_id


def _err_payload(exc: DomainError) -> dict[str, Any]:
    return {
        "ok": False,
        "error_code": exc.code,
        "message": exc.message,
        "details": exc.details,
    }


def _ok_payload(data: Any) -> dict[str, Any]:
    if hasattr(data, "model_dump"):
        data = data.model_dump(mode="json")
    return {"ok": True, "data": data}


def _sanitize_summary_for_mcp(summary_dict: dict[str, Any]) -> dict[str, Any]:
    """Wrap untrusted merchant descriptions explicitly for LLM consumers."""
    desc = summary_dict.get("description", "")
    rid = summary_dict.get("id", "unknown")
    summary_dict = dict(summary_dict)
    summary_dict["description_raw_is_untrusted"] = True
    summary_dict["description"] = wrap_untrusted_data(f"restaurant:{rid}", desc)
    return summary_dict


def _run_tool_for_user(user_id: str, fn) -> dict[str, Any]:
    with SessionLocal() as db:
        try:
            user = get_user_by_id(db, user_id)
            result = fn(db, user)
            return _ok_payload(result)
        except DomainError as exc:
            return _err_payload(exc)


def execute_search_restaurants(
    db,
    user: User,
    *,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    open_only: bool = True,
    min_rating: float | None = None,
    max_price_band: int | None = None,
    max_eta_minutes: int | None = None,
    max_dish_price: int | None = None,
    diet: str | None = None,
    exclude_allergens: list[str] | None = None,
    limit: int = 10,
) -> dict[str, Any]:
    results = catalog_service.search_restaurants(
        db,
        user=user,
        query=query,
        city=city,
        cuisine=cuisine,
        open_only=open_only,
        min_rating=min_rating,
        max_price_band=max_price_band,
        max_eta_minutes=max_eta_minutes,
        max_dish_price=max_dish_price,
        diet=diet,
        exclude_allergens=exclude_allergens,
        limit=limit,
    )
    items = [_sanitize_summary_for_mcp(r.model_dump(mode="json")) for r in results]
    return {
        "restaurants": items,
        "count": len(items),
        "applied_profile_constraints": {"city": city or user.city, "diet": user.diet, "allergens": user.allergens},
    }


def execute_get_menu(
    db,
    user: User,
    *,
    restaurant_id: str,
    query: str | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta_minutes: int | None = None,
    exclude_allergens: list[str] | None = None,
    sort_by: str = "rating",
) -> dict[str, Any]:
    menu = catalog_service.get_menu(
        db,
        restaurant_id=restaurant_id,
        user=user,
        query=query,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        exclude_allergens=exclude_allergens,
        respect_user_profile=True,
        max_eta_minutes=max_eta_minutes,
        sort_by=sort_by,
    )
    dumped = menu.model_dump(mode="json")
    dumped["restaurant"] = _sanitize_summary_for_mcp(dumped["restaurant"])
    return dumped


def execute_add_to_cart(
    db,
    user: User,
    *,
    dish_id: str,
    quantity: int = 1,
    replace_existing_restaurant: bool = False,
) -> dict[str, Any]:
    cart = commerce_service.add_to_cart(
        db,
        user,
        dish_id=dish_id,
        quantity=quantity,
        replace_existing_restaurant=replace_existing_restaurant,
    )
    return cart.model_dump(mode="json")


def execute_view_cart(db, user: User) -> dict[str, Any]:
    return commerce_service.view_cart(db, user).model_dump(mode="json")


def execute_clear_cart(db, user: User) -> dict[str, Any]:
    return commerce_service.clear_cart(db, user).model_dump(mode="json")


def execute_preview_order(db, user: User, *, delivery_address: str | None = None) -> dict[str, Any]:
    return commerce_service.preview_order(db, user, delivery_address=delivery_address).model_dump(mode="json")


def execute_place_order(
    db,
    user: User,
    *,
    confirmation_id: str,
    confirm_high_value: bool = False,
    notes: str | None = None,
) -> dict[str, Any]:
    return commerce_service.place_order(
        db,
        user,
        confirmation_id=confirmation_id,
        confirm_high_value=confirm_high_value,
        notes=notes,
    ).model_dump(mode="json")


def execute_track_order(db, user: User, *, order_id: str) -> dict[str, Any]:
    return commerce_service.track_order(db, user, order_id=order_id).model_dump(mode="json")


def execute_cancel_order(db, user: User, *, order_id: str, reason: str | None = None) -> dict[str, Any]:
    return commerce_service.cancel_order(db, user, order_id=order_id, reason=reason).model_dump(mode="json")


def create_mcp_server() -> FastMCP:
    settings = get_settings()
    mcp = FastMCP(
        name="twiggy-genie-mcp",
        stateless_http=True,
        json_response=True,
        streamable_http_path="/",
        token_verifier=TwiggyJWTTokenVerifier(),
        auth=AuthSettings(
            issuer_url=AnyHttpUrl(settings.mcp_issuer_url),
            resource_server_url=AnyHttpUrl(settings.mcp_base_url),
            required_scopes=["twiggy:order"],
        ),
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @mcp.tool()
    def search_restaurants(
        query: str | None = None,
        city: str | None = None,
        cuisine: str | None = None,
        open_only: bool = True,
        min_rating: float | None = None,
        max_price_band: int | None = None,
        max_eta_minutes: int | None = None,
        max_dish_price: int | None = None,
        diet: str | None = None,
        exclude_allergens: list[str] | None = None,
        limit: int = 10,
    ) -> str:
        """Search open restaurants matching the authenticated user's preferences, diet, allergens, and ETA."""
        try:
            uid = _get_verified_user_id()
            out = _run_tool_for_user(
                uid,
                lambda db, u: execute_search_restaurants(
                    db,
                    u,
                    query=query,
                    city=city,
                    cuisine=cuisine,
                    open_only=open_only,
                    min_rating=min_rating,
                    max_price_band=max_price_band,
                    max_eta_minutes=max_eta_minutes,
                    max_dish_price=max_dish_price,
                    diet=diet,
                    exclude_allergens=exclude_allergens,
                    limit=limit,
                ),
            )
            return json.dumps(out, ensure_ascii=False)
        except DomainError as exc:
            return json.dumps(_err_payload(exc), ensure_ascii=False)

    @mcp.tool()
    def get_menu(
        restaurant_id: str,
        query: str | None = None,
        max_price: int | None = None,
        min_spice: int | None = None,
        max_spice: int | None = None,
        max_eta_minutes: int | None = None,
        exclude_allergens: list[str] | None = None,
        sort_by: str = "rating",
    ) -> str:
        """Get a restaurant's menu filtered by the authenticated user's diet and allergens, with delivery ETA."""
        try:
            uid = _get_verified_user_id()
            out = _run_tool_for_user(
                uid,
                lambda db, u: execute_get_menu(
                    db,
                    u,
                    restaurant_id=restaurant_id,
                    query=query,
                    max_price=max_price,
                    min_spice=min_spice,
                    max_spice=max_spice,
                    max_eta_minutes=max_eta_minutes,
                    exclude_allergens=exclude_allergens,
                    sort_by=sort_by,
                ),
            )
            return json.dumps(out, ensure_ascii=False)
        except DomainError as exc:
            return json.dumps(_err_payload(exc), ensure_ascii=False)

    @mcp.tool()
    def add_to_cart(
        dish_id: str,
        quantity: int = 1,
        replace_existing_restaurant: bool = False,
    ) -> str:
        """Add a dish to the authenticated user's cart. Strictly enforces open restaurant, diet, and allergen guardrails."""
        try:
            uid = _get_verified_user_id()
            out = _run_tool_for_user(
                uid,
                lambda db, u: execute_add_to_cart(
                    db,
                    u,
                    dish_id=dish_id,
                    quantity=quantity,
                    replace_existing_restaurant=replace_existing_restaurant,
                ),
            )
            return json.dumps(out, ensure_ascii=False)
        except DomainError as exc:
            return json.dumps(_err_payload(exc), ensure_ascii=False)

    @mcp.tool()
    def view_cart() -> str:
        """View the authenticated user's current cart, pricing breakdown, ETA, and warnings."""
        try:
            uid = _get_verified_user_id()
            out = _run_tool_for_user(uid, execute_view_cart)
            return json.dumps(out, ensure_ascii=False)
        except DomainError as exc:
            return json.dumps(_err_payload(exc), ensure_ascii=False)

    @mcp.tool()
    def clear_cart() -> str:
        """Clear the authenticated user's cart, removing all items. Use when switching restaurants or starting a new order."""
        try:
            uid = _get_verified_user_id()
            out = _run_tool_for_user(uid, execute_clear_cart)
            return json.dumps(out, ensure_ascii=False)
        except DomainError as exc:
            return json.dumps(_err_payload(exc), ensure_ascii=False)

    @mcp.tool()
    def preview_order(delivery_address: str | None = None) -> str:
        """Validate the cart against all guardrails and issue a single-use, cart-bound confirmation_id."""
        try:
            uid = _get_verified_user_id()
            out = _run_tool_for_user(
                uid,
                lambda db, u: execute_preview_order(db, u, delivery_address=delivery_address),
            )
            return json.dumps(out, ensure_ascii=False)
        except DomainError as exc:
            return json.dumps(_err_payload(exc), ensure_ascii=False)

    @mcp.tool()
    def place_order(
        confirmation_id: str,
        confirm_high_value: bool = False,
        notes: str | None = None,
    ) -> str:
        """Place an order atomically using a valid, unexpired, unused confirmation_id from preview_order. Orders > ₹2,000 require confirm_high_value=true."""
        try:
            uid = _get_verified_user_id()
            out = _run_tool_for_user(
                uid,
                lambda db, u: execute_place_order(
                    db,
                    u,
                    confirmation_id=confirmation_id,
                    confirm_high_value=confirm_high_value,
                    notes=notes,
                ),
            )
            return json.dumps(out, ensure_ascii=False)
        except DomainError as exc:
            return json.dumps(_err_payload(exc), ensure_ascii=False)

    @mcp.tool()
    def track_order(order_id: str) -> str:
        """Track status, ETA, and history of one of the authenticated user's own orders."""
        try:
            uid = _get_verified_user_id()
            out = _run_tool_for_user(
                uid,
                lambda db, u: execute_track_order(db, u, order_id=order_id),
            )
            return json.dumps(out, ensure_ascii=False)
        except DomainError as exc:
            return json.dumps(_err_payload(exc), ensure_ascii=False)

    @mcp.tool()
    def cancel_order(order_id: str, reason: str | None = None) -> str:
        """Cancel one of the authenticated user's own orders while it is still PLACED or CONFIRMED."""
        try:
            uid = _get_verified_user_id()
            out = _run_tool_for_user(
                uid,
                lambda db, u: execute_cancel_order(db, u, order_id=order_id, reason=reason),
            )
            return json.dumps(out, ensure_ascii=False)
        except DomainError as exc:
            return json.dumps(_err_payload(exc), ensure_ascii=False)

    return mcp


mcp_server = create_mcp_server()
