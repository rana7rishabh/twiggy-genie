"""Main FastAPI application combining Twiggy Commerce REST API and MCP Streamable HTTP server."""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import auth, cart, catalog, eval as eval_api, genie, orders
from app.config import get_settings
from app.db import SessionLocal, init_db
from app.mcp_server import create_mcp_server
from app.models import Dish, Restaurant
from app.schemas import DomainError
from app.seed import seed_catalog


def create_app() -> FastAPI:
    settings = get_settings()
    mcp_instance = create_mcp_server()
    mcp_http_app = mcp_instance.streamable_http_app()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db()
        with SessionLocal() as db:
            if db.query(Restaurant).count() == 0 or db.query(Dish).count() == 0:
                seed_catalog(db)
        # Run the MCP Streamable HTTP session manager inside the FastAPI lifespan.
        async with mcp_instance.session_manager.run():
            yield

    application = FastAPI(
        title="Twiggy Genie API",
        version="1.0.0",
        description="AI-powered food ordering platform: REST Commerce API, Authenticated MCP Server (Streamable HTTP), and Genie Agent.",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(DomainError)
    async def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    @application.get("/health", tags=["system"])
    def health_check():
        with SessionLocal() as db:
            r_count = db.query(Restaurant).count()
            d_count = db.query(Dish).count()
            dialect = db.bind.dialect.name if db.bind is not None else "unknown"
        return {
            "status": "ok",
            "app": settings.app_name,
            "database_dialect": dialect,
            "restaurants": r_count,
            "dishes": d_count,
            "mcp_endpoint": "/mcp",
            "gemini_configured": bool(settings.gemini_api_key and not settings.gemini_api_key.startswith("your-")),
            "gemini_model": settings.gemini_model,
        }

    # REST routers (shared service layer with MCP)
    application.include_router(auth.router)
    application.include_router(catalog.router)
    application.include_router(cart.router)
    application.include_router(orders.router)
    application.include_router(genie.router)
    application.include_router(eval_api.router)

    # Mount official MCP Streamable HTTP server at /mcp
    application.mount("/mcp", mcp_http_app)
    return application


app = create_app()
