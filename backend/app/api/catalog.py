"""Catalog REST endpoints: restaurants, menus, dish search."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_optional_user
from app.db import get_db
from app.models import User
from app.schemas import RestaurantMenuResponse, RestaurantSummaryResponse
from app.services import catalog_service

router = APIRouter(tags=["catalog"])


@router.get("/restaurants", response_model=list[RestaurantSummaryResponse])
def list_restaurants(
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    open_only: bool = True,
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    max_eta_minutes: int | None = Query(default=None, ge=5, le=180),
    diet: str | None = None,
    max_dish_price: int | None = Query(default=None, ge=1),
    limit: int = Query(default=30, ge=1, le=120),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> list[RestaurantSummaryResponse]:
    return catalog_service.search_restaurants(
        db,
        user=user,
        query=query,
        city=city,
        cuisine=cuisine,
        open_only=open_only,
        min_rating=min_rating,
        max_price_band=max_price_band,
        max_eta_minutes=max_eta_minutes,
        diet=diet,
        max_dish_price=max_dish_price,
        limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=RestaurantMenuResponse)
def restaurant_menu(
    restaurant_id: str,
    query: str | None = None,
    diet: str | None = None,
    max_price: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=5, le=180),
    respect_user_profile: bool = True,
    sort_by: str = Query(default="rating", pattern="^(rating|price_asc|price_desc|eta)$"),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> RestaurantMenuResponse:
    return catalog_service.get_menu(
        db,
        restaurant_id=restaurant_id,
        user=user,
        query=query,
        diet=diet,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        respect_user_profile=respect_user_profile,
        max_eta_minutes=max_eta_minutes,
        sort_by=sort_by,
    )


@router.get("/dishes")
def search_dishes(
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    max_price: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=5, le=180),
    open_only: bool = True,
    limit: int = Query(default=20, ge=1, le=50),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    return catalog_service.search_dishes(
        db,
        user=user,
        query=query,
        city=city,
        cuisine=cuisine,
        diet=diet,
        max_price=max_price,
        min_spice=min_spice,
        max_spice=max_spice,
        max_eta_minutes=max_eta_minutes,
        open_only=open_only,
        limit=limit,
    )
