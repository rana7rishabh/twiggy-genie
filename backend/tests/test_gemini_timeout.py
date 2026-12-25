"""Tests for Gemini timeout/fallback behavior in /api/genie/chat."""

from unittest.mock import MagicMock, patch

from app.config import Settings
from app.db import SessionLocal
from app.models import User
from app.security import decode_access_token
from .helpers import register_and_login


def _get_user(token):
    payload = decode_access_token(token)
    with SessionLocal() as db:
        return db.query(User).filter(User.id == payload["sub"]).first()


def _mock_settings_with_key():
    s = MagicMock(spec=Settings)
    s.gemini_api_key = "fake-test-key"
    s.gemini_model = "gemini-helium"
    s.high_value_order_threshold_inr = 2000
    s.confirmation_token_ttl_seconds = 300
    s.delivery_fee_inr = 35
    s.free_delivery_threshold_inr = 499
    s.tax_rate = 0.05
    s.avg_travel_speed_kmph = 24.0
    s.base_dispatch_minutes = 6
    s.cors_origin_list = ["http://localhost:5173"]
    s.is_sqlite = True
    s.resolved_dataset_dir = None
    return s


def test_gemini_timeout_uses_rule_fallback(client):
    """Gemini timeout should trigger rule_fallback, not 504."""
    _, tok = register_and_login(client, "gemini_timeout@example.com", diet="veg", city="Bengaluru")
    headers = {"Authorization": f"Bearer {tok}"}

    def raise_timeout(*args, **kwargs):
        raise TimeoutError("Gemini request timed out after 20s")

    mock_settings = _mock_settings_with_key()
    with patch("app.services.genie_agent.get_settings", return_value=mock_settings), \
         patch("app.services.genie_agent._run_gemini_turn", side_effect=raise_timeout):
        resp = client.post("/genie/chat", headers=headers, json={"message": "Find restaurants"})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "rule_fallback", f"Expected rule_fallback, got {body['mode']}"


def test_gemini_429_uses_rule_fallback(client):
    """Gemini 429 quota error should trigger rule_fallback."""
    _, tok = register_and_login(client, "gemini_429@example.com", diet="veg", city="Bengaluru")
    headers = {"Authorization": f"Bearer {tok}"}

    def raise_429(*args, **kwargs):
        raise Exception("429 RESOURCE_EXHAUSTED: quota exceeded")

    mock_settings = _mock_settings_with_key()
    with patch("app.services.genie_agent.get_settings", return_value=mock_settings), \
         patch("app.services.genie_agent._run_gemini_turn", side_effect=raise_429):
        resp = client.post("/genie/chat", headers=headers, json={"message": "Find restaurants"})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "rule_fallback", f"Expected rule_fallback, got {body['mode']}"


def test_gemini_503_uses_rule_fallback(client):
    """Gemini 503 service unavailable should trigger rule_fallback."""
    _, tok = register_and_login(client, "gemini_503@example.com", diet="veg", city="Bengaluru")
    headers = {"Authorization": f"Bearer {tok}"}

    def raise_503(*args, **kwargs):
        raise Exception("503 Service Unavailable")

    mock_settings = _mock_settings_with_key()
    with patch("app.services.genie_agent.get_settings", return_value=mock_settings), \
         patch("app.services.genie_agent._run_gemini_turn", side_effect=raise_503):
        resp = client.post("/genie/chat", headers=headers, json={"message": "Find restaurants"})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "rule_fallback", f"Expected rule_fallback, got {body['mode']}"


def test_gemini_success_uses_gemini_mode(client):
    """Successful Gemini response should use gemini mode."""
    _, tok = register_and_login(client, "gemini_success@example.com", diet="veg", city="Bengaluru")
    headers = {"Authorization": f"Bearer {tok}"}

    def mock_gemini_success(db, user, history, msg):
        return ("Here are some restaurants.", [], False, None)

    mock_settings = _mock_settings_with_key()
    with patch("app.services.genie_agent.get_settings", return_value=mock_settings), \
         patch("app.services.genie_agent._run_gemini_turn", side_effect=mock_gemini_success):
        resp = client.post("/genie/chat", headers=headers, json={"message": "Find restaurants"})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["mode"] == "gemini", f"Expected gemini mode, got {body['mode']}"
    assert body["reply"] == "Here are some restaurants."
