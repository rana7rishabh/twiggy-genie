"""Tests for cart, preview, confirmation_id integrity, transactions, lifecycle, and per-user isolation."""

from datetime import timedelta

from app.db import SessionLocal, utcnow
from app.models import ConfirmationToken
from .helpers import register_and_login


def test_full_cart_preview_place_track_cancel_lifecycle(client):
    _, token = register_and_login(client, "bob@example.com", diet="nonveg", allergens=[])
    h = {"Authorization": f"Bearer {token}"}

    # Add D0001 from R001
    r1 = client.post("/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1})
    assert r1.status_code == 200
    cart = r1.json()
    assert cart["restaurant_id"] == "R001"
    assert cart["item_count"] == 1
    assert cart["total_inr"] > cart["subtotal_inr"]

    # Preview generates single-use confirmation_id
    prev = client.post("/cart/preview", headers=h, json={})
    assert prev.status_code == 200
    pdata = prev.json()
    cid = pdata["confirmation_id"]
    assert cid.startswith("cnf_")
    assert pdata["requires_high_value_confirmation"] is False

    # Place order succeeds atomically & clears cart
    ord_resp = client.post("/orders", headers=h, json={"confirmation_id": cid})
    assert ord_resp.status_code == 201, ord_resp.text
    order = ord_resp.json()
    assert order["status"] == "PLACED"
    assert order["total_inr"] == pdata["total_inr"]
    assert client.get("/cart", headers=h).json()["item_count"] == 0

    # Reusing confirmation_id must FAIL (409)
    reuse = client.post("/orders", headers=h, json={"confirmation_id": cid})
    assert reuse.status_code == 409

    # Track order works
    tr = client.get(f"/orders/{order['id']}", headers=h)
    assert tr.status_code == 200
    assert tr.json()["status"] == "PLACED"

    # Cancel order works once, second cancel fails
    can = client.post(f"/orders/{order['id']}/cancel", headers=h, json={"reason": "Changed mind"})
    assert can.status_code == 200
    assert can.json()["status"] == "CANCELLED"
    assert client.post(f"/orders/{order['id']}/cancel", headers=h).status_code == 409


def test_confirmation_invalidated_on_cart_change_and_expiry(client):
    _, token = register_and_login(client, "carol@example.com", diet="nonveg")
    h = {"Authorization": f"Bearer {token}"}

    client.post("/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1})
    cid = client.post("/cart/preview", headers=h, json={}).json()["confirmation_id"]

    # Mutate cart after preview -> confirmation_id must fail
    client.patch("/cart/items/D0001", headers=h, json={"quantity": 2})
    mismatch = client.post("/orders", headers=h, json={"confirmation_id": cid})
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "CONFIRMATION_CART_MISMATCH"

    # Fresh preview, then force expiration in DB
    cid2 = client.post("/cart/preview", headers=h, json={}).json()["confirmation_id"]
    with SessionLocal() as db:
        tok = db.query(ConfirmationToken).filter(ConfirmationToken.id == cid2).first()
        tok.expires_at = utcnow() - timedelta(seconds=10)
        db.commit()
    exp = client.post("/orders", headers=h, json={"confirmation_id": cid2})
    assert exp.status_code == 409
    assert exp.json()["error"]["code"] == "CONFIRMATION_EXPIRED"


def test_per_user_isolation(client):
    _, token_a = register_and_login(client, "usera@example.com", diet="nonveg")
    _, token_b = register_and_login(client, "userb@example.com", diet="nonveg")
    ha = {"Authorization": f"Bearer {token_a}"}
    hb = {"Authorization": f"Bearer {token_b}"}

    # User A adds and previews
    client.post("/cart/items", headers=ha, json={"dish_id": "D0001", "quantity": 1})
    cid_a = client.post("/cart/preview", headers=ha, json={}).json()["confirmation_id"]

    # User B has empty cart and cannot redeem User A's confirmation_id
    assert client.get("/cart", headers=hb).json()["item_count"] == 0
    steal = client.post("/orders", headers=hb, json={"confirmation_id": cid_a})
    assert steal.status_code == 403

    # User A places order; User B cannot list, track, or cancel it
    order_a = client.post("/orders", headers=ha, json={"confirmation_id": cid_a}).json()
    assert len(client.get("/orders", headers=hb).json()) == 0
    assert client.get(f"/orders/{order_a['id']}", headers=hb).status_code == 403
    assert client.post(f"/orders/{order_a['id']}/cancel", headers=hb).status_code == 403


def test_single_restaurant_cart_rule(client):
    _, token = register_and_login(client, "dave@example.com", diet="nonveg")
    h = {"Authorization": f"Bearer {token}"}
    assert client.post("/cart/items", headers=h, json={"dish_id": "D0001", "quantity": 1}).status_code == 200
    # Dish D0026 belongs to R002
    conflict = client.post("/cart/items", headers=h, json={"dish_id": "D0026", "quantity": 1})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "DIFFERENT_RESTAURANT"

    replaced = client.post("/cart/items", headers=h, json={"dish_id": "D0026", "quantity": 1, "replace_existing_restaurant": True})
    assert replaced.status_code == 200
    assert replaced.json()["restaurant_id"] == "R002"
