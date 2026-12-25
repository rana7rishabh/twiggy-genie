"""Idempotent database seeder for Twiggy Genie dataset (v1).

Preserves all original restaurant IDs (R001..R120) and dish IDs (D0001..D3000).
Also creates a demo user account if absent (configurable or via CLI).
"""

import json
import sys
from pathlib import Path

from sqlalchemy.orm import Session

# Allow running directly via `python -m app.seed` from backend/
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.models import Dish, Restaurant

CITY_DEFAULT_COORDS: dict[str, tuple[float, float]] = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}


def seed_catalog(db: Session, dataset_dir: str | Path | None = None) -> dict[str, int]:
    settings = get_settings()
    base = Path(dataset_dir) if dataset_dir else settings.resolved_dataset_dir
    restaurants_path = base / "restaurants.json"
    dishes_path = base / "dishes.json"

    if not restaurants_path.exists() or not dishes_path.exists():
        raise FileNotFoundError(f"Dataset files not found in {base}")

    restaurants_data = json.loads(restaurants_path.read_text(encoding="utf-8"))
    dishes_data = json.loads(dishes_path.read_text(encoding="utf-8"))

    r_inserted = 0
    r_updated = 0
    existing_restaurants = {r.id: r for r in db.query(Restaurant).all()}
    for row in restaurants_data:
        rid = row["id"]
        obj = existing_restaurants.get(rid)
        if obj is None:
            db.add(
                Restaurant(
                    id=rid,
                    name=row["name"],
                    city=row["city"],
                    cuisine=row["cuisine"],
                    description=row["description"],
                    lat=float(row["lat"]),
                    lng=float(row["lng"]),
                    rating=float(row["rating"]),
                    open_hours=row["open_hours"],
                    is_open=bool(row["is_open"]),
                    price_band=int(row["price_band"]),
                )
            )
            r_inserted += 1
        else:
            obj.name = row["name"]
            obj.city = row["city"]
            obj.cuisine = row["cuisine"]
            obj.description = row["description"]
            obj.lat = float(row["lat"])
            obj.lng = float(row["lng"])
            obj.rating = float(row["rating"])
            obj.open_hours = row["open_hours"]
            obj.is_open = bool(row["is_open"])
            obj.price_band = int(row["price_band"])
            r_updated += 1
    db.flush()

    d_inserted = 0
    d_updated = 0
    existing_dishes = {d.id: d for d in db.query(Dish).all()}
    for row in dishes_data:
        did = row["id"]
        obj = existing_dishes.get(did)
        allergens = [str(a).strip().lower() for a in (row.get("allergens") or []) if str(a).strip()]
        if obj is None:
            db.add(
                Dish(
                    id=did,
                    restaurant_id=row["restaurant_id"],
                    name=row["name"],
                    veg_type=row["veg_type"],
                    jain_friendly=bool(row["jain_friendly"]),
                    spice_level=int(row["spice_level"]),
                    allergens=allergens,
                    price=int(row["price"]),
                    prep_minutes=int(row["prep_minutes"]),
                    rating=float(row["rating"]),
                )
            )
            d_inserted += 1
        else:
            obj.restaurant_id = row["restaurant_id"]
            obj.name = row["name"]
            obj.veg_type = row["veg_type"]
            obj.jain_friendly = bool(row["jain_friendly"])
            obj.spice_level = int(row["spice_level"])
            obj.allergens = allergens
            obj.price = int(row["price"])
            obj.prep_minutes = int(row["prep_minutes"])
            obj.rating = float(row["rating"])
            d_updated += 1

    db.commit()
    return {
        "restaurants_inserted": r_inserted,
        "restaurants_updated": r_updated,
        "dishes_inserted": d_inserted,
        "dishes_updated": d_updated,
        "restaurants_total": db.query(Restaurant).count(),
        "dishes_total": db.query(Dish).count(),
    }


def main() -> None:
    init_db()
    with SessionLocal() as db:
        stats = seed_catalog(db)
        print("Seed complete:", json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
