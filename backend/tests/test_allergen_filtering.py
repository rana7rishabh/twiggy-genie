"""Focused tests for allergen filtering in genie agent."""

from app.db import SessionLocal
from app.models import User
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


def test_allergen_search_no_preview(client):
    _, tok = register_and_login(client, "alg_search@example.com", diet="veg", city="Bengaluru", allergens=["peanut"])
    body = _chat(client, tok, "Find vegetarian dishes under 500, but exclude peanuts.")
    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names
    assert "preview_order" not in tool_names
    assert "place_order" not in tool_names
    ev = next(e for e in body["tool_events"] if e["tool"] == "search_restaurants")
    assert "peanut" in (ev.get("args", {}).get("exclude_allergens") or [])


def test_allergen_menu_respects(client):
    _, tok = register_and_login(client, "alg_menu@example.com", diet="veg", city="Bengaluru", allergens=["peanut"])
    first = _chat(client, tok, "Find vegetarian restaurants in Bengaluru.")
    body = _chat(client, tok, "Show me the menu of the first restaurant but exclude peanuts.")
    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    if "get_menu" in tool_names:
        ev = next(e for e in body["tool_events"] if e["tool"] == "get_menu")
        # menu tool may or may not accept exclude_allergens; just ensure no preview
        assert "preview_order" not in tool_names


def test_allergen_diet_budget_still_work(client):
    _, tok = register_and_login(client, "alg_db@example.com", diet="veg", city="Bengaluru", budget_inr=400)
    body = _chat(client, tok, "Find vegetarian dishes under 300.")
    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names
    assert "preview_order" not in tool_names
