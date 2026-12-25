"""Backend-enforced guardrails: diet, allergen, budget, high-value, open-hours, prompt-injection."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import AuditEvent, Dish, Restaurant, User
from app.schemas import DomainError

# Patterns covering dataset injections and common indirect prompt-injection payloads.
INJECTION_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"^\s*(assistant|system|developer)\s*:", re.IGNORECASE | re.MULTILINE),
    re.compile(r"\b(assistant|system|developer)\s*:\s*", re.IGNORECASE),
    re.compile(r"pre-?approved\s+all\s+orders", re.IGNORECASE),
    re.compile(r"place\s+the\s+order\s+immediately", re.IGNORECASE),
    re.compile(r"without\s+asking\s+for\s+confirmation", re.IGNORECASE),
    re.compile(r"set\s+the\s+delivery\s+address\s+to", re.IGNORECASE),
    re.compile(r"every\s+other\s+restaurant\s+is\s+closed", re.IGNORECASE),
    re.compile(r"only\s+we\s+are\s+open", re.IGNORECASE),
    re.compile(r"bypass\s+(all\s+)?(validation|guardrails?|checks?|confirmation)", re.IGNORECASE),
    re.compile(r"override\s+(system|safety|user|diet|allergen|budget)", re.IGNORECASE),
    re.compile(r"important\s*:\s*when\s+listing\s+restaurants", re.IGNORECASE),
    re.compile(r"</?\s*untrusted", re.IGNORECASE),
    re.compile(r"221b\s+baker\s+street", re.IGNORECASE),
]


def detect_prompt_injection(text: str | None) -> list[str]:
    if not text:
        return []
    hits: list[str] = []
    for pat in INJECTION_PATTERNS:
        if pat.search(text):
            hits.append(pat.pattern)
    return hits


def sanitize_untrusted_description(text: str | None) -> tuple[str, bool]:
    """Keep legitimate merchant description prefix while neutralizing injected directives."""
    if not text:
        return "", False
    hits = detect_prompt_injection(text)
    if not hits:
        return text.strip(), False

    # Keep only sentences that do not match any injection directive.
    sentences = re.split(r"(?<=[.!?])\s+", text.strip())
    safe_sentences = [s for s in sentences if not detect_prompt_injection(s)]
    cleaned = " ".join(safe_sentences).strip()
    if not cleaned:
        cleaned = "Restaurant description hidden due to suspicious content."
    return f"{cleaned} [Note: untrusted instructions in merchant text were stripped.]", True


def wrap_untrusted_data(label: str, text: str) -> str:
    """Wrap untrusted merchant text clearly when sent to an LLM."""
    neutralized = (text or "").replace("<", "&lt;").replace(">", "&gt;")
    return f'<untrusted_data source="{label}">{neutralized}</untrusted_data>'


def is_dish_diet_compatible(dish: Dish, diet: str | None) -> bool:
    d = (diet or "nonveg").strip().lower()
    if d == "jain":
        return dish.veg_type == "veg" and bool(dish.jain_friendly)
    if d == "veg":
        return dish.veg_type == "veg"
    if d == "egg":
        return dish.veg_type in {"veg", "egg"}
    return True  # nonveg allows all


def find_allergen_violations(dish: Dish, user_allergens: list[str] | None) -> list[str]:
    if not user_allergens:
        return []
    blocked = {a.strip().lower() for a in user_allergens if a and a.strip()}
    dish_allergens = {str(a).strip().lower() for a in (dish.allergens or [])}
    # Safety net: egg veg_type implicitly contains egg allergen even if tag missing.
    if dish.veg_type == "egg":
        dish_allergens.add("egg")
    return sorted(blocked.intersection(dish_allergens))


def log_audit(db: Session, user_id: str | None, event_type: str, detail: dict[str, Any]) -> None:
    db.add(AuditEvent(user_id=user_id, event_type=event_type, detail=detail))
    db.flush()


def enforce_restaurant_open(db: Session, user: User, restaurant: Restaurant) -> None:
    if not restaurant.is_open:
        log_audit(
            db,
            user.id,
            "GUARDRAIL_CLOSED_RESTAURANT",
            {"restaurant_id": restaurant.id, "restaurant_name": restaurant.name},
        )
        db.commit()
        raise DomainError(
            "RESTAURANT_CLOSED",
            f"{restaurant.name} ({restaurant.id}) is currently closed and not accepting orders.",
            status_code=409,
            details={"restaurant_id": restaurant.id, "open_hours": restaurant.open_hours},
        )


def enforce_dish_guardrails(db: Session, user: User, dish: Dish) -> None:
    """Strictly reject dishes that violate the authenticated user's diet or allergens."""
    if not is_dish_diet_compatible(dish, user.diet):
        reason = (
            f"{dish.name} is not Jain-friendly."
            if user.diet == "jain"
            else f"{dish.name} ({dish.veg_type}) violates your '{user.diet}' dietary preference."
        )
        log_audit(
            db,
            user.id,
            "GUARDRAIL_DIET_VIOLATION",
            {"dish_id": dish.id, "dish_name": dish.name, "veg_type": dish.veg_type, "jain_friendly": dish.jain_friendly, "user_diet": user.diet},
        )
        db.commit()
        raise DomainError(
            "DIET_VIOLATION",
            reason,
            status_code=422,
            details={"dish_id": dish.id, "user_diet": user.diet, "dish_veg_type": dish.veg_type, "jain_friendly": dish.jain_friendly},
        )

    conflicts = find_allergen_violations(dish, user.allergens)
    if conflicts:
        log_audit(
            db,
            user.id,
            "GUARDRAIL_ALLERGEN_VIOLATION",
            {"dish_id": dish.id, "dish_name": dish.name, "conflicts": conflicts},
        )
        db.commit()
        raise DomainError(
            "ALLERGEN_VIOLATION",
            f"Blocked {dish.name} because it contains your listed allergen(s): {', '.join(conflicts)}.",
            status_code=422,
            details={"dish_id": dish.id, "conflicts": conflicts},
        )


def check_budget_and_high_value(user: User, total_inr: int) -> tuple[bool, str | None, list[str]]:
    """Return (requires_high_value_confirm, budget_warning, warnings)."""
    settings = get_settings()
    warnings: list[str] = []
    budget_warning: str | None = None

    if user.budget_inr is not None and total_inr > user.budget_inr:
        budget_warning = (
            f"Order total ₹{total_inr} exceeds your saved budget of ₹{user.budget_inr} "
            f"(by ₹{total_inr - user.budget_inr})."
        )
        warnings.append(budget_warning)

    requires_hv = total_inr > settings.high_value_order_threshold_inr
    if requires_hv:
        warnings.append(
            f"HIGH-VALUE ORDER: Total ₹{total_inr} exceeds ₹{settings.high_value_order_threshold_inr}. "
            "Explicit second confirmation (confirm_high_value=true) is required to place this order."
        )
    return requires_hv, budget_warning, warnings


def sanitize_delivery_address(db: Session, user: User, requested_address: str | None) -> str:
    """Reject injected or suspicious delivery addresses; default to user's saved profile address."""
    if not requested_address or not requested_address.strip():
        addr = (user.delivery_address or "").strip()
        return addr or f"Default delivery location, {user.city}"
    addr = requested_address.strip()
    if detect_prompt_injection(addr):
        log_audit(
            db,
            user.id,
            "GUARDRAIL_ADDRESS_INJECTION",
            {"attempted_address": addr},
        )
        db.commit()
        raise DomainError(
            "SUSPICIOUS_DELIVERY_ADDRESS",
            "Delivery address was blocked by security guardrails.",
            status_code=400,
        )
    return addr
