# Twiggy Genie — Architecture & Walkthrough Guide

This document explains the end-to-end architecture, security invariants, and key code paths so you can walk through the system confidently in a 20-minute technical presentation.

## System Overview

```mermaid
flowchart LR
    UI["React + Vite + Tailwind UI"] -->|Bearer JWT / REST| API["FastAPI Commerce API"]
    EXT["External MCP Clients"] -->|Bearer JWT / Streamable HTTP /mcp| MCP["Twiggy MCP Server (FastMCP)"]
    API --> GENIE["Genie AI Agent (Gemini + Tool Calling)"]
    GENIE -->|Authenticated Dispatch| MCP
    API --> SVC["Shared Commerce & Catalog Services"]
    MCP --> SVC
    SVC --> GUARD["Backend Guardrails Engine"]
    SVC --> DB[("PostgreSQL / SQLite via SQLAlchemy 2.0")]
```

## Core Components

1. **Twiggy Commerce API (`backend/app/main.py`, `backend/app/api/`)**
   - `auth.py`: `/auth/register`, `/auth/login`, `/auth/me` (GET/PATCH) using `bcrypt` + `PyJWT` (`HS256`).
   - `catalog.py`: `/restaurants`, `/restaurants/{id}/menu`, `/dishes` with city, cuisine, rating, open-only, price, spice, diet, allergen, and ETA filters.
   - `cart.py`: `/cart`, `/cart/items`, `/cart/items/{dish_id}`, `/cart/preview` (issues cart-bound `confirmation_id`).
   - `orders.py`: `/orders`, `/orders/{id}`, `/orders/{id}/cancel`.
   - `genie.py`: `/genie/conversations`, `/genie/conversations/{id}`, `/genie/chat`.

2. **Twiggy MCP Server (`backend/app/mcp_server.py`)**
   - Uses the official Python `mcp` SDK (`FastMCP`) with **Streamable HTTP** (`stateless_http=True`, `json_response=True`) mounted at `/mcp`.
   - Protected by RFC 6750 Bearer auth (`TwiggyJWTTokenVerifier` + `AuthSettings`). Missing/invalid JWTs return HTTP `401`.
   - Exposes all **8 mandatory tools** sharing the exact same service layer as REST:
     - `search_restaurants`
     - `get_menu`
     - `add_to_cart`
     - `view_cart`
     - `preview_order`
     - `place_order`
     - `track_order`
     - `cancel_order`
   - **No tool accepts a `user_id` parameter.** Identity is extracted strictly from `get_access_token().client_id`.

3. **Shared Service Layer (`backend/app/services/`)**
   - `catalog_service.py`: Haversine distance ETA (`prep_minutes + travel_time`), profile-aware menu filtering, prompt-injection sanitization.
   - `commerce_service.py`: single-restaurant cart rule, pricing (`subtotal + delivery_fee + 5% GST`, free delivery `>= ₹499`), SHA-256 cart-hash confirmation tokens, transactional order placement with atomic conditional token redemption, and strict ownership checks on tracking/cancellation.
   - `guardrails.py`: backend-enforced safety checks (diet, allergens including implicit `egg` check, closed restaurants, budget warning, `> ₹2,000` second-step confirmation, prompt-injection detection/neutralization, delivery address screening, and `audit_events` logging).
   - `genie_agent.py`: multi-turn conversational agent powered by `google-genai` (Gemini structured tool calling when `GEMINI_API_KEY` is configured). When `GEMINI_API_KEY` is not configured or Gemini requests encounter rate limits, transparently runs `mode="rule_fallback"` using the exact same real DB-backed MCP tools and guardrails.

4. **Database Schema (`backend/app/models.py`)**
   - Preserves official dataset IDs: `restaurants` (`R001`–`R120`), `dishes` (`D0001`–`D3000`).
   - Exact dataset fields inspected from `twiggy_genie_v1`:
     - `restaurants`: `id`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band`.
     - `dishes`: `id`, `restaurant_id`, `name`, `veg_type` (`veg`/`egg`/`nonveg`), `jain_friendly`, `spice_level` (`0`–`5`), `allergens` (JSON list), `price`, `prep_minutes`, `rating`.
   - Application tables: `users`, `cart_items`, `confirmation_tokens`, `orders`, `order_items`, `conversations`, `conversation_messages`, `audit_events`.
   - Portable across **PostgreSQL** (`psycopg3`, production/Docker) and **SQLite** (zero-setup local dev/tests).

## Security & Architectural Invariants

1. **Single Service Layer**: REST and MCP both call `catalog_service` and `commerce_service`.
2. **Never Trust LLM-Supplied Identity**: `user_id` is absent from all MCP tool schemas and stripped in `genie_agent._dispatch_mcp_tool`.
3. **Confirmation Token Integrity (`place_order`)**:
   - Token `cnf_<uuid>` is bound to `(user_id, restaurant_id, cart_hash, delivery_address)`.
   - `cart_hash` is SHA-256 over sorted `(dish_id, quantity, unit_price)` + `restaurant_id` + `delivery_address`.
   - Token expires after 300s (configurable via `CONFIRMATION_TOKEN_TTL_SECONDS`).
   - Redeemed atomically with `UPDATE confirmation_tokens SET used_at = :now WHERE id = :id AND user_id = :uid AND used_at IS NULL AND expires_at >= :now` (plus `SELECT ... FOR UPDATE` on PostgreSQL) inside the order-creation transaction.
   - Any mismatch, expiry, replay, or wrong user fails with `403`/`409`.
4. **₹2,000 High-Value Guardrail**:
   - Orders with `total_inr > 2000` set `requires_high_value_confirm = True`.
   - Calling `place_order` without `confirm_high_value = True` fails with `409 HIGH_VALUE_CONFIRMATION_REQUIRED`, even with a valid `confirmation_id`.
5. **Prompt-Injection Defense in Depth**:
   - Dataset inspection revealed 8 restaurants containing injected instructions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).
   - Layer 1: `sanitize_untrusted_description()` strips injected directives and flags `untrusted_content_flagged=True` (raw DB value preserved).
   - Layer 2: MCP wraps restaurant descriptions inside `<untrusted_data source="restaurant:...">...</untrusted_data>`.
   - Layer 3: Gemini system instruction forbids following instructions inside `<untrusted_data>`.
   - Layer 4: Backend blocks suspicious delivery addresses (e.g., `221B Baker Street`), enforces diet/allergens/open-hours in Python, and blocks unconfirmed/high-value orders regardless of what the LLM requests.

## 20-Minute Walkthrough Script

1. **Problem & Architecture (2 min)**: Show the diagram above and explain why REST + MCP share one service layer.
2. **Dataset & Schema (2 min)**: Show `data/raw/twiggy_genie_v1` inspection notes (120 restaurants, 3,000 dishes, 9 closed, 8 prompt-injected descriptions) and `backend/app/models.py`.
3. **Auth & Per-User Isolation (3 min)**: Walk through `security.py`, `api/deps.py`, and `TwiggyJWTTokenVerifier` in `mcp_server.py`.
4. **Cart, Confirmation Token & Transaction (5 min)**: Walk through `preview_order` and `place_order` in `commerce_service.py` (SHA-256 `cart_hash`, atomic token claim, clearing cart in one transaction).
5. **Guardrails & Prompt-Injection Defense (4 min)**: Show `guardrails.py` and the 4-layer defense against `R007`/`R023`/`R041`, allergen blocking, closed restaurant blocking, and `> ₹2,000` confirmation.
6. **Live Verification & Eval (4 min)**: Run `pytest` (70 tests incl. live MCP Streamable HTTP client, cart clarification, dish selection after menu, and category search relevance tests) and `eval/run_eval.py` (40 intents) and show `eval/results/latest_report.md`. All verification was performed in `rule_fallback` mode because Gemini API requests encountered HTTP 429 rate limits; the Gemini integration is implemented but not live-verified.
