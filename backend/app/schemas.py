"""Pydantic v2 schemas for Twiggy Genie REST API and service layer."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

DietType = Literal["jain", "veg", "egg", "nonveg"]
OrderStatusType = Literal[
    "PLACED", "CONFIRMED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"
]

VALID_CITIES = {"Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"}
KNOWN_ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}


class DomainError(Exception):
    """Typed domain error shared cleanly between REST API and MCP server."""

    def __init__(self, code: str, message: str, status_code: int = 400, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


# --- Auth & User Profile ---

class UserRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)
    city: str = Field(default="Bengaluru", max_length=64)
    diet: DietType = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    budget_inr: int | None = Field(default=None, ge=50, le=50000)
    delivery_address: str = Field(default="", max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, v: list[str]) -> list[str]:
        return sorted({a.strip().lower() for a in v if a and a.strip()})


class EvalTokenRequest(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(default="Bengaluru", max_length=64)
    budget: int | None = Field(default=None, ge=50, le=50000)

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, v: list[str]) -> list[str]:
        return sorted({a.strip().lower() for a in v if a and a.strip()})

    @field_validator("city")
    @classmethod
    def validate_city(cls, v: str) -> str:
        v = v.strip()
        if v not in VALID_CITIES:
            raise ValueError("Unknown city")
        return v


class EvalTokenResponse(BaseModel):
    token: str


class UserLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserProfileUpdateRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    city: str | None = Field(default=None, max_length=64)
    diet: DietType | None = None
    allergens: list[str] | None = None
    budget_inr: int | None = Field(default=None, ge=50, le=50000)
    clear_budget: bool = False
    delivery_address: str | None = Field(default=None, max_length=500)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        return sorted({a.strip().lower() for a in v if a and a.strip()})


class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    full_name: str
    city: str
    diet: str
    allergens: list[str]
    budget_inr: int | None
    delivery_address: str
    lat: float
    lng: float
    created_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user: UserProfileResponse


# --- Catalog ---

class DishResponse(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int | None = None
    diet_compatible: bool = True
    allergen_conflict: list[str] = Field(default_factory=list)


class RestaurantSummaryResponse(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    untrusted_content_flagged: bool = False
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float | None = None
    eta_minutes: int | None = None


class RestaurantMenuResponse(BaseModel):
    restaurant: RestaurantSummaryResponse
    dishes: list[DishResponse]
    filtered_out_count: int = 0


# --- Cart, Preview & Orders ---

class AddToCartRequest(BaseModel):
    dish_id: str = Field(min_length=1, max_length=16)
    quantity: int = Field(default=1, ge=1, le=50)
    replace_existing_restaurant: bool = False


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(ge=0, le=50)


class CartItemView(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    restaurant_name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    unit_price_inr: int
    quantity: int
    line_total_inr: int
    prep_minutes: int


class CartResponse(BaseModel):
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_is_open: bool | None = None
    items: list[CartItemView]
    item_count: int
    subtotal_inr: int
    delivery_fee_inr: int
    tax_inr: int
    total_inr: int
    eta_minutes: int | None = None
    cart_hash: str
    warnings: list[str] = Field(default_factory=list)


class PreviewOrderRequest(BaseModel):
    delivery_address: str | None = Field(default=None, max_length=500)


class OrderPreviewResponse(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    delivery_address: str
    items: list[CartItemView]
    subtotal_inr: int
    delivery_fee_inr: int
    tax_inr: int
    total_inr: int
    eta_minutes: int
    cart_hash: str
    requires_confirmation: bool = True
    requires_high_value_confirmation: bool = False
    high_value_threshold_inr: int = 2000
    warnings: list[str] = Field(default_factory=list)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(min_length=4, max_length=64)
    confirm_high_value: bool = False
    notes: str | None = Field(default=None, max_length=500)


class OrderItemResponse(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: str
    allergens: list[str]
    unit_price_inr: int
    quantity: int
    line_total_inr: int


class OrderResponse(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    delivery_address: str
    subtotal_inr: int
    delivery_fee_inr: int
    tax_inr: int
    total_inr: int
    eta_minutes: int
    confirmation_id: str
    notes: str | None
    status_history: list[dict[str, Any]]
    items: list[OrderItemResponse]
    created_at: datetime
    updated_at: datetime


class CancelOrderRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


# --- Genie Chat ---

class GenieChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(min_length=1, max_length=2000)


class GenieMessageResponse(BaseModel):
    id: int
    role: str
    content: str
    tool_events: list[dict[str, Any]] | None = None
    created_at: datetime


class GenieChatResponse(BaseModel):
    conversation_id: str
    reply: str
    tool_events: list[dict[str, Any]] = Field(default_factory=list)
    requires_clarification: bool = False
    pending_confirmation: dict[str, Any] | None = None
    mode: str = "gemini"


class ConversationSummaryResponse(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[GenieMessageResponse] | None = None
