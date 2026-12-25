"""Tests for M1: Authentication, JWT validation, and user profile management."""

from .helpers import register_and_login


def test_register_login_and_profile_update(client):
    data, token = register_and_login(
        client,
        "alice@example.com",
        city="Bengaluru",
        diet="veg",
        allergens=["Peanut", "dairy"],
        budget_inr=450,
    )
    assert data["user"]["diet"] == "veg"
    assert data["user"]["allergens"] == ["dairy", "peanut"]
    assert data["user"]["budget_inr"] == 450

    # Duplicate registration blocked
    dup = client.post(
        "/auth/register",
        json={"email": "alice@example.com", "password": "SecurePass123!", "full_name": "Alice 2"},
    )
    assert dup.status_code == 409

    # Wrong password rejected
    bad_login = client.post("/auth/login", json={"email": "alice@example.com", "password": "wrong"})
    assert bad_login.status_code == 401

    # Valid login works
    good_login = client.post("/auth/login", json={"email": "alice@example.com", "password": "SecurePass123!"})
    assert good_login.status_code == 200
    assert good_login.json()["access_token"]

    # Authenticated profile fetch & update
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"

    upd = client.patch("/auth/me", headers=headers, json={"diet": "jain", "allergens": ["gluten"], "budget_inr": 300})
    assert upd.status_code == 200
    assert upd.json()["diet"] == "jain"
    assert upd.json()["allergens"] == ["gluten"]
    assert upd.json()["budget_inr"] == 300


def test_auth_required_and_bad_token(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer not-a-jwt"}).status_code == 401
    assert client.get("/cart").status_code == 401
    assert client.get("/orders").status_code == 401
