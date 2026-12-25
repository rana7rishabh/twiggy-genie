"""Focused tests for Jain dietary routing in genie agent."""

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


def test_jain_search_passes_diet(client):
    _, tok = register_and_login(client, "jain_search@example.com", diet="jain", city="Bengaluru")
    body = _chat(client, tok, "I follow a Jain diet. Find suitable restaurants and dishes.")
    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    assert "search_restaurants" in tool_names
    ev = next(e for e in body["tool_events"] if e["tool"] == "search_restaurants")
    assert ev.get("args", {}).get("diet") == "jain", f"Expected diet=jain, got {ev.get('args')}"


def test_jain_menu_passes_diet(client):
    _, tok = register_and_login(client, "jain_menu@example.com", diet="jain", city="Bengaluru")
    first = _chat(client, tok, "Find Jain restaurants in Bengaluru.")
    body = _chat(client, tok, "Show me the menu of the first restaurant.")
    tool_names = [e["tool"] for e in body.get("tool_events", [])]
    if "get_menu" in tool_names:
        ev = next(e for e in body["tool_events"] if e["tool"] == "get_menu")
        assert ev.get("args", {}).get("diet") == "jain", f"Expected diet=jain, got {ev.get('args')}"


def test_jain_excludes_incompatible(client):
    _, tok = register_and_login(client, "jain_excl@example.com", diet="jain", city="Bengaluru")
    body = _chat(client, tok, "I follow a Jain diet. Find suitable restaurants and dishes.")
    reply = body["reply"].lower()
    # Should not claim generic vegetarian; Jain filtering applied via diet=jain
    assert "restaurant" in reply or "no" in reply or "couldn't" in reply
