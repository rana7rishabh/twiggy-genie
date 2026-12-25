"""Pytest configuration and shared fixtures for Twiggy Genie backend tests."""

import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Use a dedicated SQLite database for automated tests BEFORE importing app modules.
TEST_DB_PATH = BACKEND_DIR / "test_twiggy_genie.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH.as_posix()}"
os.environ["GEMINI_API_KEY"] = ""  # Keep tests deterministic & zero-cost

from app.config import get_settings  # noqa: E402
get_settings.cache_clear()

from fastapi.testclient import TestClient  # noqa: E402
from app.db import SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import AuditEvent, CartItem, ConfirmationToken, Conversation, ConversationMessage, Order, OrderItem, User  # noqa: E402
from app.seed import seed_catalog  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    init_db()
    with SessionLocal() as db:
        seed_catalog(db)
    yield
    engine.dispose()
    for suffix in ("", "-wal", "-shm"):
        p = Path(str(TEST_DB_PATH) + suffix)
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass


@pytest.fixture(autouse=True)
def clean_user_state():
    """Keep seeded catalog intact while isolating mutable user/cart/order state per test."""
    with SessionLocal() as db:
        db.query(OrderItem).delete()
        db.query(Order).delete()
        db.query(ConfirmationToken).delete()
        db.query(CartItem).delete()
        db.query(ConversationMessage).delete()
        db.query(Conversation).delete()
        db.query(AuditEvent).delete()
        db.query(User).delete()
        db.commit()
    yield


@pytest.fixture(scope="session")
def client(setup_test_db):
    with TestClient(app) as c:
        yield c


def register_and_login(client: TestClient, email: str, password: str = "SecurePass123!", **overrides) -> tuple[dict, str]:
    payload = {
        "email": email,
        "password": password,
        "full_name": overrides.pop("full_name", "Test User"),
        "city": overrides.pop("city", "Bengaluru"),
        "diet": overrides.pop("diet", "nonveg"),
        "allergens": overrides.pop("allergens", []),
        "budget_inr": overrides.pop("budget_inr", None),
        "delivery_address": overrides.pop("delivery_address", "12 MG Road, Indiranagar, Bengaluru"),
    }
    payload.update(overrides)
    resp = client.post("/auth/register", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data, data["access_token"]
