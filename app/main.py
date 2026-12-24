"""TEMPLATE-MIND FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.middleware.error_handlers import app_error_handler
from app.api.middleware.request_context import RequestContextMiddleware
from app.api.routers.reports import router as reports_router
from app.api.routers.submissions import router as submissions_router
from app.api.routers.templates import router as templates_router
from app.core.config import get_settings
from app.core.errors import AppError, ConfigurationError
from app.core.logging import configure_logging
from app.db.session import check_database, create_db_engine, create_session_factory, session_scope


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings)
    engine = create_db_engine(settings)
    check_database(engine)
    application.state.settings = settings
    application.state.engine = engine
    application.state.session_factory = create_session_factory(engine)
    application.state.session_context = session_scope
    try:
        yield
    finally:
        engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="TEMPLATE-MIND",
        description="AI-Based Dynamic Report Generator",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    try:
        cors_origins = get_settings().cors_allowed_origins
    except ConfigurationError:
        cors_origins = []
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )
    app.add_exception_handler(AppError, app_error_handler)
    app.include_router(templates_router)
    app.include_router(submissions_router)
    app.include_router(reports_router)

    @app.get("/health", tags=["system"])
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
