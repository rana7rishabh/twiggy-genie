"""Catalog service: restaurant search, menu retrieval, dish search, and Haversine ETA calculation.

Shared by both FastAPI REST endpoints and the MCP server.
"""

from __future__ import annotations

import math

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Dish, Restaurant, User
from app.schemas import DishResponse, DomainError, RestaurantMenuResponse, RestaurantSummaryResponse
from app.services.guardrails import (
    find_allergen_violations,
    is_dish_diet_compatible,
    sanitize_untrusted_description,
)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def estimate_travel_minutes(lat1: float, lng1: float, lat2: float, lng2: float) -> tuple[float, int]:
    settings = get_settings()
    dist_km = haversine_km(lat1, lng1, lat2, lng2)
    travel = math.ceil((dist_km / max(settings.avg_travel_speed_kmph, 1.0)) * 60.0)
    # Realistic floor/cap for intra-city delivery
    travel_minutes = max(3, min(travel, 60))
    return round(dist_km, 2), travel_minutes


def estimate_eta_minutes(prep_minutes: int, user_lat: float | None, user_lng: float | None, rest_lat: float, rest_lng: float) -> tuple[float | None, int]:
    if user_lat is None or user_lng is None:
        return None, int(prep_minutes) + 12
    dist_km, travel_minutes = estimate_travel_minutes(user_lat, user_lng, rest_lat, rest_lng)
    return dist_km, int(prep_minutes) + travel_minutes


def _to_restaurant_summary(
    restaurant: Restaurant,
    avg_prep_minutes: int,
    user: User | None = None,
    sanitize: bool = True,
) -> RestaurantSummaryResponse:
    desc, flagged = sanitize_untrusted_description(restaurant.description) if sanitize else (restaurant.description, False)
    dist_km, eta = estimate_eta_minutes(
        avg_prep_minutes,
        user.lat if user else None,
        user.lng if user else None,
        restaurant.lat,
        restaurant.lng,
    )
    return RestaurantSummaryResponse(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=desc,
        untrusted_content_flagged=flagged,
        lat=restaurant.lat,
        lng=restaurant.lng,
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        distance_km=dist_km,
        eta_minutes=eta,
    )


def search_restaurants(
    db: Session,
    user: User | None = None,
    *,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    open_only: bool = True,
    min_rating: float | None = None,
    max_price_band: int | None = None,
    max_eta_minutes: int | None = None,
    diet: str | None = None,
    max_dish_price: int | None = None,
    exclude_allergens: list[str] | None = None,
    limit: int = 15,
) -> list[RestaurantSummaryResponse]:
    """Search restaurants with optional city, cuisine, rating, price, ETA, diet, and dish filters."""
    q = db.query(Restaurant)

    effective_city = city.strip() if city and city.strip() else (user.city if user else None)
    if effective_city and effective_city.lower() != "all":
        q = q.filter(func.lower(Restaurant.city) == effective_city.strip().lower())

    if cuisine and cuisine.strip():
        q = q.filter(func.lower(Restaurant.cuisine).contains(cuisine.strip().lower()))

    if open_only:
        q = q.filter(Restaurant.is_open.is_(True))

    if min_rating is not None:
        q = q.filter(Restaurant.rating >= float(min_rating))

    if max_price_band is not None:
        q = q.filter(Restaurant.price_band <= int(max_price_band))

    restaurants = q.order_by(Restaurant.rating.desc(), Restaurant.id.asc()).all()

    # Precompute average prep minutes per restaurant
    prep_rows = db.query(Dish.restaurant_id, func.avg(Dish.prep_minutes)).group_by(Dish.restaurant_id).all()
    avg_preps = {rid: int(round(avg_p or 15)) for rid, avg_p in prep_rows}

    # Preload dishes if query/diet/max_dish_price/allergen filter is specified
    effective_diet = (diet or (user.diet if user else None) or "").strip().lower()
    blocked_allergens = sorted(
        {
            a.strip().lower()
            for a in (list(exclude_allergens or []) + list(user.allergens if user else []))
            if a and a.strip()
        }
    )
    need_dish_filter = bool(query or max_dish_price or effective_diet in {"jain", "veg", "egg"} or blocked_allergens)
    dishes_by_rest: dict[str, list[Dish]] = {}
    if need_dish_filter:
        rest_ids = [r.id for r in restaurants]
        if rest_ids:
            for d in db.query(Dish).filter(Dish.restaurant_id.in_(rest_ids)).all():
                dishes_by_rest.setdefault(d.restaurant_id, []).append(d)

    q_lower = query.strip().lower() if query and query.strip() else None
    results: list[RestaurantSummaryResponse] = []
    for r in restaurants:
        summary = _to_restaurant_summary(r, avg_preps.get(r.id, 15), user=user, sanitize=True)

        if max_eta_minutes is not None and summary.eta_minutes is not None and summary.eta_minutes > max_eta_minutes:
            continue

        if q_lower:
            name_hit = (
                q_lower in r.name.lower()
                or q_lower in r.cuisine.lower()
                or q_lower in r.id.lower()
                or any(q_lower in d.name.lower() for d in dishes_by_rest.get(r.id, []))
            )
            if not name_hit:
                continue

        if need_dish_filter and (max_dish_price or effective_diet in {"jain", "veg", "egg"} or blocked_allergens):
            r_dishes = dishes_by_rest.get(r.id, [])
            compatible = [
                d
                for d in r_dishes
                if is_dish_diet_compatible(d, effective_diet or "nonveg")
                and not find_allergen_violations(d, blocked_allergens)
                and (max_dish_price is None or d.price <= max_dish_price)
                and (
                    not q_lower
                    or (max_dish_price is None and (q_lower in r.name.lower() or q_lower in r.cuisine.lower() or q_lower in r.id.lower() or q_lower in d.name.lower()))
                    or (max_dish_price is not None and q_lower in d.name.lower())
                )
            ]
            if not compatible:
                continue

        results.append(summary)

    # Sort by rating desc, then ETA asc
    results.sort(key=lambda s: (-s.rating, s.eta_minutes if s.eta_minutes is not None else 999))
    return results[: max(1, min(limit, 120))]


def get_menu(
    db: Session,
    restaurant_id: str,
    user: User | None = None,
    *,
    query: str | None = None,
    diet: str | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    exclude_allergens: list[str] | None = None,
    respect_user_profile: bool = True,
    max_eta_minutes: int | None = None,
    sort_by: str = "rating",
) -> RestaurantMenuResponse:
    """Retrieve a restaurant's menu with ETA, diet/allergen flags, and optional filtering."""
    rid = restaurant_id.strip().upper()
    restaurant = db.query(Restaurant).filter(func.upper(Restaurant.id) == rid).first()
    if restaurant is None:
        raise DomainError("RESTAURANT_NOT_FOUND", f"Restaurant '{restaurant_id}' not found.", status_code=404)

    all_dishes = db.query(Dish).filter(Dish.restaurant_id == restaurant.id).all()
    avg_prep = int(round(sum(d.prep_minutes for d in all_dishes) / max(len(all_dishes), 1)))
    summary = _to_restaurant_summary(restaurant, avg_prep, user=user, sanitize=True)

    effective_diet = (diet.strip().lower() if diet else (user.diet if (user and respect_user_profile) else None))
    blocked_allergens = sorted(
        {
            a.strip().lower()
            for a in (list(exclude_allergens or []) + (list(user.allergens) if (user and respect_user_profile) else []))
            if a and a.strip()
        }
    )

    q_lower = query.strip().lower() if query and query.strip() else None
    output: list[DishResponse] = []
    filtered_out = 0
    for d in all_dishes:
        diet_ok = is_dish_diet_compatible(d, effective_diet) if effective_diet else True
        conflicts = find_allergen_violations(d, blocked_allergens)
        _, dish_eta = estimate_eta_minutes(
            d.prep_minutes,
            user.lat if user else None,
            user.lng if user else None,
            restaurant.lat,
            restaurant.lng,
        )

        # Apply strict filtering when requested or respecting user profile
        if respect_user_profile and (not diet_ok or conflicts):
            filtered_out += 1
            continue
        if diet and not diet_ok:
            filtered_out += 1
            continue
        if exclude_allergens and conflicts:
            filtered_out += 1
            continue
        if max_price is not None and d.price > max_price:
            filtered_out += 1
            continue
        if min_spice is not None and d.spice_level < min_spice:
            filtered_out += 1
            continue
        if max_spice is not None and d.spice_level > max_spice:
            filtered_out += 1
            continue
        if max_eta_minutes is not None and dish_eta > max_eta_minutes:
            filtered_out += 1
            continue
        if q_lower and q_lower not in d.name.lower():
            filtered_out += 1
            continue

        output.append(
            DishResponse(
                id=d.id,
                restaurant_id=d.restaurant_id,
                name=d.name,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens or []),
                price=d.price,
                prep_minutes=d.prep_minutes,
                rating=d.rating,
                eta_minutes=dish_eta,
                diet_compatible=diet_ok,
                allergen_conflict=conflicts,
            )
        )

    if sort_by == "price_asc":
        output.sort(key=lambda x: (x.price, -x.rating))
    elif sort_by == "price_desc":
        output.sort(key=lambda x: (-x.price, -x.rating))
    elif sort_by == "eta":
        output.sort(key=lambda x: (x.eta_minutes or 999, -x.rating))
    else:
        output.sort(key=lambda x: (-x.rating, x.price))

    return RestaurantMenuResponse(restaurant=summary, dishes=output, filtered_out_count=filtered_out)


def search_dishes(
    db: Session,
    user: User | None = None,
    *,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    max_eta_minutes: int | None = None,
    open_only: bool = True,
    limit: int = 20,
) -> list[dict]:
    """Cross-restaurant dish search respecting authenticated user diet/allergen profile."""
    q = db.query(Dish, Restaurant).join(Restaurant, Dish.restaurant_id == Restaurant.id)

    effective_city = city.strip() if city and city.strip() else (user.city if user else None)
    if effective_city and effective_city.lower() != "all":
        q = q.filter(func.lower(Restaurant.city) == effective_city.lower())
    if open_only:
        q = q.filter(Restaurant.is_open.is_(True))
    if cuisine and cuisine.strip():
        q = q.filter(func.lower(Restaurant.cuisine).contains(cuisine.strip().lower()))
    if query and query.strip():
        ql = query.strip().lower()
        q = q.filter(func.lower(Dish.name).contains(ql) | func.lower(Restaurant.cuisine).contains(ql))
    if max_price is not None:
        q = q.filter(Dish.price <= int(max_price))
    if min_spice is not None:
        q = q.filter(Dish.spice_level >= int(min_spice))
    if max_spice is not None:
        q = q.filter(Dish.spice_level <= int(max_spice))

    effective_diet = (diet.strip().lower() if diet else (user.diet if user else "nonveg"))
    blocked_allergens = list(user.allergens) if user else []

    rows = q.all()
    hits: list[dict] = []
    for d, r in rows:
        if not is_dish_diet_compatible(d, effective_diet):
            continue
        if find_allergen_violations(d, blocked_allergens):
            continue
        dist_km, eta = estimate_eta_minutes(
            d.prep_minutes,
            user.lat if user else None,
            user.lng if user else None,
            r.lat,
            r.lng,
        )
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        desc, flagged = sanitize_untrusted_description(r.description)
        hits.append(
            {
                "dish_id": d.id,
                "dish_name": d.name,
                "restaurant_id": r.id,
                "restaurant_name": r.name,
                "city": r.city,
                "cuisine": r.cuisine,
                "restaurant_description": desc,
                "untrusted_content_flagged": flagged,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": list(d.allergens or []),
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "rating": d.rating,
                "distance_km": dist_km,
                "eta_minutes": eta,
            }
        )

    hits.sort(key=lambda x: (-x["rating"], x["price"], x["eta_minutes"]))
    return hits[: max(1, min(limit, 50))]
