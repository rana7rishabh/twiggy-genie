"""Shared helper utilities for Twiggy Genie tests."""

from fastapi.testclient import TestClient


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
