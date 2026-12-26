"""Regression tests for intent-routing fixes.

Covers:
1. Vegetarian restaurant search under ₹300 → search only, no order preview
2. Menu request using "first restaurant" → resolves context, calls get_menu
3. Search requests never calling order-preview tools
4. Menu requests never modifying the cart
5. Repeated preview requests not changing cart contents
6. Duplicate additions behaving correctly (ask clarification instead of duplicating)
7. Order placement requiring explicit confirmation
"""

from app.db import SessionLocal
from app.models import CartItem, Order, User
from app.security import decode_access_token
from .helpers import register_and_login


def _chat(client, token, message, conversation_id=None):
    headers = {"Authorization": f"Bearer {token}"}
    payload = {"message": message}
    if conversation_id:
        payload["conversation_id"] = conversation_id
    resp = client.post("/genie/chat", headers=headers, json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _get_db_user(db, token):
    payload = decode_access_token(token)
    return db.query(User).filter(User.id == payload["sub"]).first()


def _cart_count(db, user):
    return db.query(CartItem).filter(CartItem.user_id == user.id).count()


def _order_count(db, user):
    return db.query(Order).filter(Order.user_id == user.id).count()


# ------------------------------------------------------------------
# Test 1 & 3: Vegetarian restaurant search under ₹300 → search only
# ------------------------------------------------------------------
def test_vegetarian_restaurant_search_under_300(client):
    """Test A: 'Find vegetarian restaurants within ₹300' searches, never orders."""
    _, tok = register_and_login(client, "search_veg@example.com", diet="veg")
    body = _chat(client, tok, "Find vegetarian restaurants within ₹300.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names, f"Expected search_restaurants, got {tool_names}"
    assert "add_to_cart" not in tool_names, f"Should not auto-add to cart, got {tool_names}"
    assert "preview_order" not in tool_names, f"Should not auto-preview, got {tool_names}"
    assert "place_order" not in tool_names, f"Should not auto-place order, got {tool_names}"

    reply = body["reply"].lower()
    assert "restaurant" in reply, f"Reply should mention restaurants: {reply}"

    # Cart must remain empty
    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        assert _cart_count(db, user) == 0, f"Cart should be empty after search, got {_cart_count(db, user)} items"


def test_search_requests_never_call_order_preview_tools(client):
    """Test 3: Generic search requests must not trigger add_to_cart/preview_order."""
    _, tok = register_and_login(client, "search_gen@example.com", diet="nonveg")
    body = _chat(client, tok, "Show me restaurants in Bengaluru under 400 rupees.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "add_to_cart" not in tool_names
    assert "preview_order" not in tool_names
    assert "place_order" not in tool_names

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        assert _cart_count(db, user) == 0


# ------------------------------------------------------------------
# Test 2 & 4: Menu request using "first restaurant" → context resolution
# ------------------------------------------------------------------
def test_menu_using_first_restaurant(client):
    """Test B: 'Show me the menu of the first restaurant' resolves from context."""
    _, tok = register_and_login(client, "menu_ctx@example.com", diet="veg")

    # Turn 1: search for restaurants
    first = _chat(client, tok, "Find vegetarian restaurants in Bengaluru under 350.")
    assert "search_restaurants" in [e["tool"] for e in first.get("tool_events", [])]
    conv_id = first["conversation_id"]

    # Extract first restaurant ID from tool events
    rest_id = None
    for ev in first.get("tool_events", []):
        if ev.get("tool") == "search_restaurants" and ev.get("ok"):
            rests = ev.get("result", {}).get("data", {}).get("restaurants", [])
            if rests:
                rest_id = rests[0]["id"]
                break
    assert rest_id is not None, "Search should return at least one restaurant"

    # Turn 2: menu of the first restaurant (same conversation)
    second = _chat(client, tok, "Show me the menu of the first restaurant.", conversation_id=conv_id)

    tool_names = [e["tool"] for e in second.get("tool_events", [])]
    assert "get_menu" in tool_names, f"Expected get_menu, got {tool_names}"
    assert "add_to_cart" not in tool_names, f"Menu browse should not auto-add, got {tool_names}"
    assert "preview_order" not in tool_names, f"Menu browse should not auto-preview, got {tool_names}"

    reply = second["reply"].lower()
    assert "menu" in reply, f"Reply should mention menu: {reply}"

    # Cart must remain empty after menu browse
    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        assert _cart_count(db, user) == 0, f"Cart should be empty after menu browse, got {_cart_count(db, user)} items"


def test_menu_requests_never_modify_cart(client):
    """Test 4: Menu requests must not add items to the cart."""
    _, tok = register_and_login(client, "menu_cart@example.com", diet="nonveg")

    first = _chat(client, tok, "Find restaurants in Mumbai.")
    conv_id = first["conversation_id"]

    rest_id = None
    for ev in first.get("tool_events", []):
        if ev.get("tool") == "search_restaurants" and ev.get("ok"):
            rests = ev.get("result", {}).get("data", {}).get("restaurants", [])
            if rests:
                rest_id = rests[0]["id"]
                break
    assert rest_id is not None

    _chat(client, tok, f"Show me the menu of {rest_id}.", conversation_id=conv_id)

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        assert _cart_count(db, user) == 0, "Menu request must not modify cart"


# ------------------------------------------------------------------
# Test 5 & 6: Repeated preview / duplicate addition handling
# ------------------------------------------------------------------
def test_repeated_preview_does_not_change_cart(client):
    """Test 5: Sending the same order preview request twice must not duplicate cart items."""
    _, tok = register_and_login(client, "repeat_prev@example.com", diet="veg", city="Bengaluru")

    # Turn 1: order something → preview created
    first = _chat(client, tok, "order a dessert under 150.")
    assert "preview_order" in [e["tool"] for e in first.get("tool_events", [])]

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        count_after_first = _cart_count(db, user)

    # Turn 2: same message again → should ask clarification, not duplicate
    second = _chat(client, tok, "order a dessert under 150.")

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        count_after_second = _cart_count(db, user)

    assert count_after_second == count_after_first, (
        f"Cart should not grow on repeated preview: {count_after_first} -> {count_after_second}"
    )
    assert second.get("requires_clarification") is True or "already has items" in second["reply"].lower(), (
        f"Should ask clarification on duplicate, got: {second['reply'][:200]}"
    )


def test_duplicate_additions_ask_clarification(client):
    """Test 6: Repeated order intent with existing cart asks clarification instead of duplicating."""
    _, tok = register_and_login(client, "dup_add@example.com", diet="veg", city="Bengaluru")

    # Turn 1: create order preview (adds to cart)
    first = _chat(client, tok, "order a dessert under 150.")
    assert "add_to_cart" in [e["tool"] for e in first.get("tool_events", [])]

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        count_after_first = _cart_count(db, user)
    assert count_after_first >= 1

    # Turn 2: same message → should detect existing cart and clarify
    second = _chat(client, tok, "order a dessert under 150.")

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        count_after_second = _cart_count(db, user)

    assert count_after_second == count_after_first, (
        f"Duplicate order intent must not add again: {count_after_first} -> {count_after_second}"
    )


# ------------------------------------------------------------------
# Test 7: Order placement requires explicit confirmation
# ------------------------------------------------------------------
def test_order_placement_requires_explicit_confirmation(client):
    """Test 7: Placing an order requires a valid confirmation_id and explicit confirm."""
    _, tok = register_and_login(client, "confirm_req@example.com", diet="veg", budget_inr=400)
    headers = {"Authorization": f"Bearer {tok}"}

    # Create an order preview
    body = _chat(client, tok, "order 10 paneer biryanis for the office.")
    assert "preview_order" in [e["tool"] for e in body.get("tool_events", [])]

    confirmation_id = None
    requires_hv = False
    for ev in body.get("tool_events", []):
        if ev.get("tool") == "preview_order" and ev.get("ok"):
            preview_data = ev.get("result", {}).get("data", {})
            confirmation_id = preview_data.get("confirmation_id")
            requires_hv = preview_data.get("requires_high_value_confirmation", False)
            break
    assert confirmation_id is not None, "Preview should return a confirmation_id"

    # Attempt 1: if preview is high-value, placing WITHOUT confirm_high_value must be blocked
    if requires_hv:
        resp = client.post(
            "/orders",
            headers=headers,
            json={"confirmation_id": confirmation_id, "confirm_high_value": False},
        )
        assert resp.status_code == 409, f"High-value order without confirm should be blocked, got {resp.status_code}"
        assert resp.json()["error"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"

    # Attempt 2: place order WITH explicit confirm → should succeed
    resp = client.post(
        "/orders",
        headers=headers,
        json={"confirmation_id": confirmation_id, "confirm_high_value": requires_hv},
    )
    assert resp.status_code == 201, f"Order with explicit confirm should succeed, got {resp.status_code}"
    assert resp.json()["status"] == "PLACED"

    # Verify order exists in DB
    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        assert _order_count(db, user) == 1, "Exactly one order should exist after explicit confirmation"


# ------------------------------------------------------------------
# Bug A: Add-to-cart from specific restaurant
# ------------------------------------------------------------------
def test_add_to_cart_from_specific_restaurant(client):
    """Bug A: 'Add one Gulab Jamun from Biryani Express 31 to my cart' resolves R031 + dish, calls add_to_cart."""
    _, tok = register_and_login(client, "add_cart@example.com", diet="veg", city="Bengaluru")
    body = _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")

    print("REPLY:", body.get("reply", "")[:500])
    print("TOOL_EVENTS:", body.get("tool_events", []))
    print("CONFIRMATION:", body.get("pending_confirmation"))

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "get_menu" in tool_names, f"Expected get_menu for R031, got {tool_names}"
    assert "add_to_cart" in tool_names, f"Expected add_to_cart, got {tool_names}"
    assert "preview_order" not in tool_names, f"Add-to-cart should not auto-preview, got {tool_names}"

    # Verify add_to_cart was called with correct dish and succeeded
    add_event = None
    for ev in body.get("tool_events", []):
        if ev.get("tool") == "add_to_cart" and ev.get("ok"):
            add_event = ev
            break
    assert add_event is not None, "add_to_cart should succeed"
    add_args = add_event.get("args", {})
    assert add_args.get("dish_id") == "D0751", f"Expected dish D0751 (Gulab Jamun from R031), got {add_args.get('dish_id')}"
    assert add_args.get("quantity") == 1, f"Expected quantity 1, got {add_args.get('quantity')}"

    # Extract cart data from the add_to_cart tool result
    cart_data = add_event.get("result", {}).get("data", {})

    # Verify add-to-cart response reports the correct cart total (₹232 = ₹187 subtotal + ₹35 delivery + ₹10 tax)
    reply = body["reply"]
    assert "₹232" in reply, f"Reply should report cart total ₹232, got: {reply[:300]}"

    # Verify delivery fee and tax fields if available
    assert cart_data.get("delivery_fee_inr") == 35, f"Expected delivery_fee_inr=35, got {cart_data.get('delivery_fee_inr')}"
    assert cart_data.get("tax_inr") == 10, f"Expected tax_inr=10, got {cart_data.get('tax_inr')}"
    assert cart_data.get("total_inr") == 232, f"Expected total_inr=232, got {cart_data.get('total_inr')}"

    # Cart should have exactly 1 item
    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        assert _cart_count(db, user) == 1, f"Cart should have exactly 1 item, got {_cart_count(db, user)}"


def test_view_cart_returns_added_item(client):
    """Viewing the cart returns the added item."""
    _, tok = register_and_login(client, "view_cart@example.com", diet="veg", city="Bengaluru")

    # Add an item first
    _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")

    # View cart
    body = _chat(client, tok, "View my cart.")
    assert "view_cart" in [e["tool"] for e in body.get("tool_events", [])]
    assert "Gulab Jamun" in body["reply"], f"Reply should mention Gulab Jamun: {body['reply']}"
    assert "₹232" in body["reply"], f"View cart reply should report ₹232 total, got: {body['reply'][:300]}"

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        assert _cart_count(db, user) == 1


def test_repeated_cart_viewing_does_not_modify(client):
    """Repeated cart viewing does not modify the cart."""
    _, tok = register_and_login(client, "repeat_view@example.com", diet="veg", city="Bengaluru")

    _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        count_before = _cart_count(db, user)

    # View cart twice
    _chat(client, tok, "View my cart.")
    _chat(client, tok, "View my cart.")

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        count_after = _cart_count(db, user)

    assert count_after == count_before, "Repeated cart viewing must not modify cart"


# ------------------------------------------------------------------
# Bug B: Preview empty cart
# ------------------------------------------------------------------
def test_preview_empty_cart(client):
    """Bug B: 'Preview my order' with empty cart returns empty-cart message, never fabricates."""
    _, tok = register_and_login(client, "preview_empty@example.com", diet="veg", city="Bengaluru")
    body = _chat(client, tok, "Preview my order.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "view_cart" in tool_names, f"Preview should call view_cart first, got {tool_names}"
    assert "add_to_cart" not in tool_names, f"Empty cart preview should not auto-add, got {tool_names}"
    assert "preview_order" not in tool_names, f"Empty cart preview should not call preview_order, got {tool_names}"
    assert "place_order" not in tool_names, f"Empty cart preview should not place order, got {tool_names}"

    reply = body["reply"].lower()
    assert "empty" in reply, f"Reply should mention empty cart: {reply}"

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        assert _cart_count(db, user) == 0, "Cart should remain empty"
        assert _order_count(db, user) == 0, "No order should be created"


def test_preview_populated_cart_uses_exact_contents(client):
    """Previewing a populated cart uses the exact cart contents."""
    _, tok = register_and_login(client, "preview_populated@example.com", diet="veg", city="Bengaluru")

    # Add an item
    add_body = _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")
    assert "add_to_cart" in [e["tool"] for e in add_body.get("tool_events", [])]

    # Preview order
    prev_body = _chat(client, tok, "Preview my order.")
    assert "view_cart" in [e["tool"] for e in prev_body.get("tool_events", [])]
    assert "preview_order" in [e["tool"] for e in prev_body.get("tool_events", [])]

    # Verify preview uses exact cart contents (Gulab Jamun from R031)
    preview_event = None
    for ev in prev_body.get("tool_events", []):
        if ev.get("tool") == "preview_order" and ev.get("ok"):
            preview_event = ev
            break
    assert preview_event is not None, "preview_order should succeed"
    preview_data = preview_event.get("result", {}).get("data", {})
    assert preview_data.get("restaurant_id") == "R031", f"Preview should be for R031, got {preview_data.get('restaurant_id')}"
    items = preview_data.get("items", [])
    assert len(items) == 1, f"Preview should have exactly 1 item, got {len(items)}"
    assert items[0]["dish_id"] == "D0751", f"Preview item should be D0751, got {items[0]['dish_id']}"
    assert preview_data.get("total_inr") == 232, f"Preview total should be ₹232, got {preview_data.get('total_inr')}"


def test_preview_twice_does_not_duplicate(client):
    """Previewing twice does not duplicate items."""
    _, tok = register_and_login(client, "preview_twice@example.com", diet="veg", city="Bengaluru")

    _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        count_before = _cart_count(db, user)

    # Preview twice
    _chat(client, tok, "Preview my order.")
    _chat(client, tok, "Preview my order.")

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        count_after = _cart_count(db, user)

    assert count_after == count_before, "Previewing twice must not duplicate items: %d -> %d" % (count_before, count_after)


def test_unrelated_previous_order_never_reused(client):
    """An unrelated previous order is never reused for a new cart preview."""
    _, tok = register_and_login(client, "no_reuse@example.com", diet="veg", budget_inr=400, city="Bengaluru")
    headers = {"Authorization": f"Bearer {tok}"}

    # Place a previous order
    body = _chat(client, tok, "order 10 paneer biryanis for the office.")
    confirmation_id = None
    for ev in body.get("tool_events", []):
        if ev.get("tool") == "preview_order" and ev.get("ok"):
            confirmation_id = ev.get("result", {}).get("data", {}).get("confirmation_id")
            break
    assert confirmation_id is not None

    # Place the order via API
    resp = client.post(
        "/orders",
        headers=headers,
        json={"confirmation_id": confirmation_id, "confirm_high_value": True},
    )
    assert resp.status_code == 201

    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        prev_order_count = _order_count(db, user)
        assert prev_order_count == 1

    # Now add a completely different item and preview — should NOT reuse the old confirmation_id
    _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")

    prev_body = _chat(client, tok, "Preview my order.")
    preview_event = None
    for ev in prev_body.get("tool_events", []):
        if ev.get("tool") == "preview_order" and ev.get("ok"):
            preview_event = ev
            break
    assert preview_event is not None
    new_cid = preview_event.get("result", {}).get("data", {}).get("confirmation_id")
    assert new_cid != confirmation_id, "New preview must not reuse the previous confirmation_id"
    assert new_cid is not None


def test_no_order_without_explicit_confirmation(client):
    """No order is placed without explicit confirmation and a valid confirmation ID."""
    _, tok = register_and_login(client, "no_confirm@example.com", diet="veg", city="Bengaluru")
    headers = {"Authorization": f"Bearer {tok}"}

    # Add an item and preview
    _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")
    prev_body = _chat(client, tok, "Preview my order.")

    confirmation_id = None
    for ev in prev_body.get("tool_events", []):
        if ev.get("tool") == "preview_order" and ev.get("ok"):
            confirmation_id = ev.get("result", {}).get("data", {}).get("confirmation_id")
            break
    assert confirmation_id is not None

    # Try to place order without confirmation_id (missing field)
    resp = client.post(
        "/orders",
        headers=headers,
        json={"confirm_high_value": False},
    )
    assert resp.status_code in (400, 422), f"Missing confirmation_id should fail, got {resp.status_code}"

    # Try to place order with invalid confirmation_id
    resp = client.post(
        "/orders",
        headers=headers,
        json={"confirmation_id": "cnf_invalid_fake_id", "confirm_high_value": False},
    )
    assert resp.status_code == 404, f"Invalid confirmation_id should fail, got {resp.status_code}"

    # No order should exist
    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        assert _order_count(db, user) == 0, "No order should exist without valid confirmation"


# ------------------------------------------------------------------
# Category discovery intent tests
# ------------------------------------------------------------------
def _get_search_event(body):
    for ev in body.get("tool_events", []):
        if ev.get("tool") == "search_restaurants":
            return ev
    return None


def test_dessert_under_price_search(client):
    """'Dessert under 200' routes to search with query+price filter, never places order."""
    _, tok = register_and_login(client, "dessert_price@example.com", diet="nonveg", city="Bengaluru")
    body = _chat(client, tok, "Dessert under 200.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names, f"Expected search_restaurants, got {tool_names}"
    assert "preview_order" not in tool_names
    assert "place_order" not in tool_names
    assert "add_to_cart" not in tool_names

    ev = _get_search_event(body)
    assert ev is not None, "search_restaurants event should exist"
    args = ev.get("args", {})
    assert args.get("query") == "dessert", f"Expected query='dessert', got {args.get('query')}"
    assert args.get("max_dish_price") == 200, f"Expected max_dish_price=200, got {args.get('max_dish_price')}"


def test_sweet_under_price_search(client):
    """'Sweet under 200' routes to search with query+price filter."""
    _, tok = register_and_login(client, "sweet_price@example.com", diet="nonveg", city="Bengaluru")
    body = _chat(client, tok, "Sweet under 200.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names, f"Expected search_restaurants, got {tool_names}"
    assert "preview_order" not in tool_names
    assert "place_order" not in tool_names

    ev = _get_search_event(body)
    assert ev is not None
    args = ev.get("args", {})
    assert args.get("query") == "sweet", f"Expected query='sweet', got {args.get('query')}"
    assert args.get("max_dish_price") == 200


def test_dessert_under_price_and_jain(client):
    """'Dessert under 200 and Jain' routes to search with query+price+diet filters."""
    _, tok = register_and_login(client, "dessert_jain@example.com", diet="nonveg", city="Bengaluru")
    body = _chat(client, tok, "Dessert under 200 and Jain.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names, f"Expected search_restaurants, got {tool_names}"
    assert "preview_order" not in tool_names
    assert "place_order" not in tool_names

    ev = _get_search_event(body)
    assert ev is not None
    args = ev.get("args", {})
    assert args.get("query") == "dessert"
    assert args.get("max_dish_price") == 200
    assert args.get("diet") == "jain"


def test_show_me_sweets_below_rupees(client):
    """'Show me sweets below ₹200' routes to search."""
    _, tok = register_and_login(client, "sweets_below@example.com", diet="nonveg", city="Bengaluru")
    body = _chat(client, tok, "Show me sweets below ₹200.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names, f"Expected search_restaurants, got {tool_names}"

    ev = _get_search_event(body)
    assert ev is not None
    args = ev.get("args", {})
    assert args.get("query") in ("sweet", "sweets"), f"Expected query 'sweet' or 'sweets', got {args.get('query')}"
    assert args.get("max_dish_price") == 200


def test_find_desserts_within_rupees(client):
    """'Find desserts within 200 rupees' routes to search."""
    _, tok = register_and_login(client, "find_desserts@example.com", diet="nonveg", city="Bengaluru")
    body = _chat(client, tok, "Find desserts within 200 rupees.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names, f"Expected search_restaurants, got {tool_names}"

    ev = _get_search_event(body)
    assert ev is not None
    args = ev.get("args", {})
    assert args.get("query") in ("dessert", "desserts"), f"Expected query 'dessert' or 'desserts', got {args.get('query')}"
    assert args.get("max_dish_price") == 200


def test_jain_sweets_under_price(client):
    """'Jain sweets under 200' routes to search with query+price+diet filters."""
    _, tok = register_and_login(client, "jain_sweets@example.com", diet="nonveg", city="Bengaluru")
    body = _chat(client, tok, "Jain sweets under 200.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names, f"Expected search_restaurants, got {tool_names}"

    ev = _get_search_event(body)
    assert ev is not None
    args = ev.get("args", {})
    assert args.get("query") in ("sweet", "sweets"), f"Expected query 'sweet' or 'sweets', got {args.get('query')}"
    assert args.get("max_dish_price") == 200
    assert args.get("diet") == "jain"


def test_add_specific_dish_still_routes_to_cart(client):
    """'Add Gulab Jamun to my cart' does not route to discovery search (may need restaurant resolution)."""
    _, tok = register_and_login(client, "add_gulab@example.com", diet="veg", city="Bengaluru")
    body = _chat(client, tok, "Add Gulab Jamun to my cart.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" not in tool_names, f"Should not route to search for add-to-cart, got {tool_names}"
    assert "preview_order" not in tool_names
    assert "place_order" not in tool_names


def test_add_dessert_to_cart_not_search(client):
    """'Add dessert to my cart' routes to add-to-cart, not discovery search."""
    _, tok = register_and_login(client, "add_dessert_cart@example.com", diet="veg", city="Bengaluru")
    body = _chat(client, tok, "Add dessert to my cart.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" not in tool_names, f"Should not route to search for add-to-cart, got {tool_names}"


# ------------------------------------------------------------------
# Whole-word category matching regression tests
# ------------------------------------------------------------------
def test_price_under_not_rice_category(client):
    """'Price under 200' must NOT trigger rice-category search ('rice' is substring of 'price')."""
    _, tok = register_and_login(client, "price_under@example.com", diet="nonveg", city="Bengaluru")
    body = _chat(client, tok, "Price under 200.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names, f"Expected search_restaurants, got {tool_names}"

    ev = _get_search_event(body)
    assert ev is not None, "search_restaurants event should exist"
    args = ev.get("args", {})
    # "rice" must NOT appear as query since "rice" is not a whole word in "price under 200"
    assert args.get("query") != "rice", f"Expected no rice query for 'price under 200', got query={args.get('query')}"


def test_rice_under_price_triggers_rice_category(client):
    """'Rice under 200' must trigger rice-category search."""
    _, tok = register_and_login(client, "rice_price@example.com", diet="nonveg", city="Bengaluru")
    body = _chat(client, tok, "Rice under 200.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names, f"Expected search_restaurants, got {tool_names}"

    ev = _get_search_event(body)
    assert ev is not None, "search_restaurants event should exist"
    args = ev.get("args", {})
    assert args.get("query") == "rice", f"Expected query='rice', got {args.get('query')}"
    assert args.get("max_dish_price") == 200


def test_desserts_under_price_still_dessert_category(client):
    """'Desserts under 200' must still trigger dessert-category search."""
    _, tok = register_and_login(client, "desserts_price@example.com", diet="nonveg", city="Bengaluru")
    body = _chat(client, tok, "Desserts under 200.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names, f"Expected search_restaurants, got {tool_names}"

    ev = _get_search_event(body)
    assert ev is not None, "search_restaurants event should exist"
    args = ev.get("args", {})
    assert args.get("query") in ("dessert", "desserts"), f"Expected query 'dessert' or 'desserts', got {args.get('query')}"
    assert args.get("max_dish_price") == 200


def test_add_gulab_jamun_still_routes_to_cart(client):
    """'Add Gulab Jamun to my cart' must not route to discovery search."""
    _, tok = register_and_login(client, "add_gulab2@example.com", diet="veg", city="Bengaluru")
    body = _chat(client, tok, "Add Gulab Jamun to my cart.")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" not in tool_names, f"Should not route to search for add-to-cart, got {tool_names}"
    assert "preview_order" not in tool_names
    assert "place_order" not in tool_names


# ------------------------------------------------------------------
# Issue 1: Cart clarification regression tests
# ------------------------------------------------------------------
def test_cart_conflict_clear_then_add(client):
    """Cart conflict: add from same restaurant when cart not empty → CLEAR clears cart and adds new item."""
    _, tok = register_and_login(client, "cart_clear@example.com", diet="veg", city="Bengaluru")
    conv_id = None

    # Turn 1: Add item → cart now has items
    first = _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")
    conv_id = first.get("conversation_id")
    assert conv_id is not None
    assert "add_to_cart" in [e["tool"] for e in first.get("tool_events", [])]

    # Turn 2: Try to add again → cart-conflict question
    second = _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.", conversation_id=conv_id)
    tool_names = [e["tool"] for e in second.get("tool_events", [])]
    assert "add_to_cart" not in tool_names, f"Should not auto-add during cart conflict, got {tool_names}"
    assert any(e.get("tool") == "_pending_cart_conflict" for e in second.get("tool_events", [])), \
        "Pending cart-conflict state should be stored"

    # Turn 3: CLEAR → cart cleared, new item added
    third = _chat(client, tok, "CLEAR", conversation_id=conv_id)
    tool_names = [e["tool"] for e in third.get("tool_events", [])]
    assert "clear_cart" in tool_names, f"Expected clear_cart, got {tool_names}"
    assert "add_to_cart" in tool_names, f"Expected add_to_cart after clear, got {tool_names}"
    assert "preview_order" not in tool_names


def test_cart_conflict_keep_view_cart(client):
    """Cart conflict: KEEP keeps current cart and shows it."""
    _, tok = register_and_login(client, "cart_keep@example.com", diet="veg", city="Bengaluru")
    conv_id = None

    _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")
    first = _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")
    conv_id = first.get("conversation_id")

    second = _chat(client, tok, "KEEP", conversation_id=conv_id)
    tool_names = [e["tool"] for e in second.get("tool_events", [])]
    assert "view_cart" in tool_names, f"Expected view_cart for KEEP, got {tool_names}"
    assert "clear_cart" not in tool_names
    assert "add_to_cart" not in tool_names


def test_cart_conflict_ambiguous_yes_reasks(client):
    """Cart conflict: ambiguous 'yes' re-asks with explicit CLEAR/KEEP choices."""
    _, tok = register_and_login(client, "cart_ambig@example.com", diet="veg", city="Bengaluru")
    conv_id = None

    _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")
    first = _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")
    conv_id = first.get("conversation_id")

    second = _chat(client, tok, "yes", conversation_id=conv_id)
    reply = second["reply"].lower()
    assert "clear" in reply and "keep" in reply, f"Should re-ask with CLEAR/KEEP, got: {reply[:200]}"
    assert "clear_cart" not in [e["tool"] for e in second.get("tool_events", [])]
    assert "add_to_cart" not in [e["tool"] for e in second.get("tool_events", [])]


# ------------------------------------------------------------------
# Issue 2: Dish selection after menu regression tests
# ------------------------------------------------------------------
def test_dish_selection_by_id(client):
    """Dish selection by ID (D0751) after menu is displayed."""
    _, tok = register_and_login(client, "dish_id_sel@example.com", diet="veg", city="Bengaluru")
    conv_id = None

    # Turn 1: Request non-existent dish → menu shown with pending_select_dish state
    first = _chat(client, tok, "Add NonExistentDish123 from Biryani Express 31 to my cart.")
    conv_id = first.get("conversation_id")
    assert conv_id is not None
    assert any(e.get("tool") == "_pending_select_dish" for e in first.get("tool_events", [])), \
        "Pending select_dish state should be stored"

    # Turn 2: Select dish by ID
    second = _chat(client, tok, "D0751", conversation_id=conv_id)
    tool_names = [e["tool"] for e in second.get("tool_events", [])]
    assert "add_to_cart" in tool_names, f"Expected add_to_cart for dish ID selection, got {tool_names}"
    add_event = next((e for e in second.get("tool_events", []) if e.get("tool") == "add_to_cart"), None)
    assert add_event is not None
    assert add_event.get("args", {}).get("dish_id") == "D0751", \
        f"Expected dish_id=D0751, got {add_event.get('args', {}).get('dish_id')}"


def test_dish_selection_by_name(client):
    """Dish selection by name after menu is displayed."""
    _, tok = register_and_login(client, "dish_name_sel@example.com", diet="veg", city="Bengaluru")
    conv_id = None

    first = _chat(client, tok, "Add NonExistentDish123 from Biryani Express 31 to my cart.")
    conv_id = first.get("conversation_id")

    second = _chat(client, tok, "Gulab Jamun", conversation_id=conv_id)
    tool_names = [e["tool"] for e in second.get("tool_events", [])]
    assert "add_to_cart" in tool_names, f"Expected add_to_cart for dish name selection, got {tool_names}"


def test_dish_id_without_pending_context(client):
    """Dish ID without pending menu context must NOT trigger add_to_cart."""
    _, tok = register_and_login(client, "dish_no_ctx@example.com", diet="veg", city="Bengaluru")
    body = _chat(client, tok, "D0751")

    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "add_to_cart" not in tool_names, f"Dish ID without pending context should not add to cart, got {tool_names}"
    assert "search_restaurants" not in tool_names

