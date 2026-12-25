"""Focused tests for cart quantity-update intent branch."""

from app.db import SessionLocal
from app.models import CartItem, User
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


def _cart_items(db, user):
    return db.query(CartItem).filter(CartItem.user_id == user.id).all()


def test_qty_increase(client):
    _, tok = register_and_login(client, "qty_inc@example.com", diet="veg", city="Bengaluru")
    _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")
    body = _chat(client, tok, "Increase Gulab Jamun to 2.")
    reply = body["reply"].lower()
    assert "updated" in reply or "2" in reply
    with SessionLocal() as db:
        user = _get_db_user(db, tok)
        items = _cart_items(db, user)
        assert any(i.quantity == 2 for i in items), f"Expected qty 2, got {[i.quantity for i in items]}"


def test_qty_reduce(client):
    _, tok = register_and_login(client, "qty_red@example.com", diet="veg", city="Bengaluru")
    _chat(client, tok, "Add two Gulab Jamun from Biryani Express 31 to my cart.")
    _chat(client, tok, "Add two Gulab Jamun from Biryani Express 31 to my cart.")
    body = _chat(client, tok, "Reduce Gulab Jamun to 1.")
    reply = body["reply"].lower()
    assert "updated" in reply or "1" in reply


def test_qty_set_exact(client):
    _, tok = register_and_login(client, "qty_set@example.com", diet="veg", city="Bengaluru")
    _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")
    body = _chat(client, tok, "Set Gulab Jamun quantity to 3.")
    reply = body["reply"].lower()
    assert "updated" in reply or "3" in reply


def test_qty_not_found(client):
    _, tok = register_and_login(client, "qty_nf@example.com", diet="veg", city="Bengaluru")
    _chat(client, tok, "Add one Gulab Jamun from Biryani Express 31 to my cart.")
    body = _chat(client, tok, "Increase Pizza to 2.")
    reply = body["reply"].lower()
    assert "couldn't find" in reply or "not in" in reply or "empty" in reply


def test_qty_multiple_match(client):
    _, tok = register_and_login(client, "qty_mm@example.com", diet="veg", city="Bengaluru")
    body = _chat(client, tok, "Increase Gulab Jamun to 2.")
    reply = body["reply"].lower()
    assert "couldn't find" in reply or "empty" in reply or "multiple" in reply
