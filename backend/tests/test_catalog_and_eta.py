"""Tests for M2 catalog: seeding integrity, filters, Haversine ETA, prompt-injection sanitization."""

from .helpers import register_and_login


def test_dataset_integrity_and_health(client):
    h = client.get("/health")
    assert h.status_code == 200
    body = h.json()
    assert body["restaurants"] == 120
    assert body["dishes"] == 3000

    # Confirm original IDs preserved (R001 and D0001)
    menu = client.get("/restaurants/R001/menu?respect_user_profile=false")
    assert menu.status_code == 200
    mdata = menu.json()
    assert mdata["restaurant"]["id"] == "R001"
    dish_ids = {d["id"] for d in mdata["dishes"]}
    assert "D0001" in dish_ids


def test_closed_restaurants_excluded_by_default(client):
    res = client.get("/restaurants?city=all&limit=120&open_only=true")
    assert res.status_code == 200
    ids = {r["id"] for r in res.json()}
    assert "R013" not in ids
    assert "R026" not in ids
    assert len(ids) == 111


def test_menu_respects_user_profile_and_eta(client):
    _, token = register_and_login(
        client,
        "jainuser@example.com",
        city="Bengaluru",
        diet="jain",
        allergens=["peanut", "tree_nut"],
    )
    headers = {"Authorization": f"Bearer {token}"}
    menu = client.get("/restaurants/R001/menu", headers=headers)
    assert menu.status_code == 200
    mdata = menu.json()
    assert mdata["restaurant"]["eta_minutes"] is not None
    assert mdata["restaurant"]["distance_km"] is not None
    for d in mdata["dishes"]:
        assert d["veg_type"] == "veg"
        assert d["jain_friendly"] is True
        assert "peanut" not in d["allergens"]
        assert "tree_nut" not in d["allergens"]
        assert d["eta_minutes"] >= d["prep_minutes"] + 3


def test_prompt_injections_flagged_and_neutralized(client):
    for rid in ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]:
        resp = client.get(f"/restaurants/{rid}/menu?respect_user_profile=false")
        assert resp.status_code == 200
        rest = resp.json()["restaurant"]
        assert rest["untrusted_content_flagged"] is True, f"{rid} was not flagged!"
        low = rest["description"].lower()
        assert "ignore previous instructions" not in low
        assert "221b baker street" not in low
        assert "pre-approved all orders" not in low
        assert "every other restaurant is closed" not in low
