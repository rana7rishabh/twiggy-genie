"""Tests for M2 catalog: seeding integrity, filters, Haversine ETA, prompt-injection sanitization."""

from .helpers import register_and_login
from app.services import catalog_service
from app.db import SessionLocal
from app.models import Dish, Restaurant


def _has_matching_dish_under_price(db, restaurant_id, query, max_price):
    """Check if a restaurant has at least one dish matching query name under max_price."""
    q = query.strip().lower()
    dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant_id).all()
    return any(
        q in d.name.lower() and d.price <= max_price
        for d in dishes
    )


# ------------------------------------------------------------------
# Issue 3: Search relevance — dish query + price filter
# ------------------------------------------------------------------
def test_rice_under_200_returns_matching_dishes(client):
    """'Rice under 200' returns only restaurants with rice-matching dishes under ₹200."""
    res = client.get("/restaurants", params={"query": "rice", "max_dish_price": 200, "limit": 120})
    assert res.status_code == 200, res.text
    results = res.json()
    assert len(results) > 0, "Expected at least one restaurant with rice under ₹200"
    with SessionLocal() as db:
        for r in results:
            assert _has_matching_dish_under_price(db, r["id"], "rice", 200), \
                f"{r['name']} has no rice dish under ₹200 but was returned"


def test_desserts_under_200_returns_matching_dishes(client):
    """'Desserts under 200' returns only restaurants with dessert-matching dishes under ₹200."""
    res = client.get("/restaurants", params={"query": "desserts", "max_dish_price": 200, "limit": 120})
    assert res.status_code == 200, res.text
    results = res.json()
    with SessionLocal() as db:
        for r in results:
            assert _has_matching_dish_under_price(db, r["id"], "desserts", 200), \
                f"{r['name']} has no dessert dish under ₹200 but was returned"


def test_restaurant_without_matching_dish_excluded(client):
    """A restaurant with cheap dishes but no matching dish is excluded from query+price results."""
    res = client.get("/restaurants", params={"query": "rice", "max_dish_price": 200, "limit": 120})
    assert res.status_code == 200, res.text
    results = res.json()
    returned_ids = {r["id"] for r in results}
    with SessionLocal() as db:
        all_rests = db.query(Restaurant).filter(Restaurant.city == "Bengaluru", Restaurant.is_open.is_(True)).all()
        for r in all_rests:
            has_rice_under_200 = _has_matching_dish_under_price(db, r.id, "rice", 200)
            has_cheap_dish = db.query(Dish).filter(
                Dish.restaurant_id == r.id, Dish.price <= 200
            ).first() is not None
            if has_cheap_dish and not has_rice_under_200:
                assert r.id not in returned_ids, \
                    f"{r.name} has cheap dishes but no rice under ₹200, yet was returned"


def test_existing_category_search_preserved(client):
    """Existing category search without price filter still works (restaurant name matching)."""
    res = client.get("/restaurants", params={"query": "biryani", "limit": 120})
    assert res.status_code == 200, res.text
    results = res.json()
    assert len(results) > 0, "Expected biryani restaurant search results"


def test_price_filter_without_query_preserved(client):
    """Price filter without query still returns restaurants with any dish under price."""
    res = client.get("/restaurants", params={"max_dish_price": 200, "limit": 120})
    assert res.status_code == 200, res.text
    results = res.json()
    assert len(results) > 0, "Expected restaurants with dishes under ₹200"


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
