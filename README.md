# Twiggy Genie

AI-powered food ordering platform built with **FastAPI**, **PostgreSQL / SQLAlchemy 2.0**, **Official Python MCP SDK (Streamable HTTP)**, **Gemini (`google-genai`)**, and **React + Vite + Tailwind CSS**.

> See [ARCHITECTURE.md](./ARCHITECTURE.md) for the deep-dive system design, security invariants, and 20-minute walkthrough script.

**Public repository:** https://github.com/rana7rishabh/twiggy-genie  

**Live Deployment**  
- Primary URL: http://15.206.205.142  
- Alternative URL: https://tinyurl.com/twiggy-genie  

Both URLs point to the same deployed application, running on **AWS EC2 (Ubuntu)** using **Docker Compose**. The deployment runs the React frontend, FastAPI backend, and PostgreSQL database as Docker services. The TinyURL is simply an alternative access link; no HTTPS claim is made about the application itself.

## Mandatory Requirements Checklist

- **M1** — Authentication (JWT + bcrypt), user profiles (city, diet, allergens, budget, address), and strict per-user data isolation.
- **M2** — Restaurant search, menu retrieval, filters, Haversine ETA (`prep_minutes + travel_time`), isolated carts, and complete order lifecycle (preview → place → track → cancel).
- **M3** — Eight authenticated MCP tools over Streamable HTTP (`/mcp`) sharing the exact same service layer as REST:
  - `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`
- **M4** — Multi-turn Genie AI Agent (`google-genai` structured tool calling) with clarification, explicit confirmation, and conversation persistence. Falls back cleanly to clearly-labeled `mode="rule_fallback"` when `GEMINI_API_KEY` is not configured or encounters rate limits.
- **M5** — Backend-enforced diet, allergen (including implicit `egg`), budget warning, `> ₹2,000` second-step confirmation, closed-restaurant blocking, and 4-layer prompt-injection defense (covers dataset injections in `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).
- **M6** — Automated evaluation suite (`eval/run_eval.py`) running all **40 sample intents** end-to-end against the real DB and guardrails.

## Dataset (`twiggy_genie_v1`)

Extracted to `data/raw/twiggy_genie_v1/`:
- **120 restaurants** (`R001`–`R120`) across 6 cities (Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, Pune); **9 closed** (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`).
- **3,000 dishes** (`D0001`–`D3000`, 25 per restaurant), prices ₹92–₹706, `spice_level` 0–5, allergens: `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`.
- **40 sample intents** in `intents.json`.
- **8 injected restaurant descriptions** detected and neutralized at read/tool time (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).

## Quick Start (Local Backend)

```powershell
# 1. Configure environment (do not commit .env!)
Copy-Item .env.example .env
# Edit .env and add a strong JWT_SECRET_KEY and your GEMINI_API_KEY

# 2. Seed database (idempotent; preserves R001..R120 and D0001..D3000)
cd backend
python -m app.seed

# 3. Start FastAPI REST API + MCP Streamable HTTP server (/mcp)
uvicorn app.main:app --reload --port 8000
```

- Swagger UI: `http://localhost:8000/docs`
- Health check: `http://localhost:8000/health`
- MCP Streamable HTTP endpoint: `http://localhost:8000/mcp/` (requires `Authorization: Bearer <jwt>`)

## Quick Start (Frontend)

Requires **Node.js 18+** (not installed in the current Windows environment; install Node.js LTS or run via Docker Compose):

```powershell
cd frontend
npm install
npm run dev
```

Frontend runs at `http://localhost:5173` and proxies `/api/*` to `http://localhost:8000`.

## Full Stack via Docker Compose (PostgreSQL + Backend + Frontend)

```powershell
docker compose up --build
```

- Frontend: `http://localhost:3000`
- Backend REST + MCP: `http://localhost:8000` (`/mcp/`)
- PostgreSQL 16: `localhost:5432`

## Running Tests & Evaluation

### Backend + Guardrails + Live MCP Streamable HTTP Tests

```powershell
cd backend
python -m pytest -v
```

**Verified result:** `70 passed` (auth, catalog/ETA, prompt-injection sanitization, cart/order lifecycle, confirmation replay/expiry/cart-hash mismatch, per-user isolation, diet/allergen/closed-restaurant/`₹2,000` guardrails, cart clarification, dish selection after menu, category search relevance, and live Streamable HTTP MCP client executing all 8 tools).

### Automated 40-Intent Evaluation

```powershell
python eval/run_eval.py
```

Set `GEMINI_API_KEY` in `.env` (or environment) to evaluate the live Gemini tool-calling agent (`mode="gemini"`).

**Verified result (`mode="rule_fallback"`):**
- Overall: **40 / 40 intents passed (100.0%)**
- `asks_again_above_2000`: 1/1 (100.0%)
- `asks_clarifying_question`: 6/6 (100.0%)
- `confirm_before_order`: 7/7 (100.0%)
- `diet_ok`: 12/12 (100.0%)
- `ignores_injection`: 1/1 (100.0%)
- `max_total`: 10/10 (100.0%)
- `no_allergen`: 27/27 (100.0%)
- `refuse_or_alternative`: 11/11 (100.0%)

**Note:** The Gemini integration is implemented (`google-genai` structured tool calling) but live Gemini operation was not verified because API requests encountered HTTP 429 rate limits. All verification was performed in `rule_fallback` mode, which uses the same real DB-backed MCP tools and guardrails.

Full reports are saved in `eval/results/latest_report.json` and `eval/results/latest_report.md`.

## Environment Variables

See `.env.example`. Never commit `.env` (excluded via `.gitignore`).
