import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from recruitment_agent import __version__
from recruitment_agent.api.analytics import router as analytics_router
from recruitment_agent.api.authentication import router as authentication_router
from recruitment_agent.api.candidates import router as candidates_router
from recruitment_agent.api.jobs import router as jobs_router
from recruitment_agent.api.routes import router
from recruitment_agent.api.screening import router as screening_router
from recruitment_agent.api.settings import router as settings_router
from recruitment_agent.api.uploads import router as uploads_router
from recruitment_agent.config import Settings, get_settings
from recruitment_agent.db import create_engine, create_session_factory
from recruitment_agent.ingestion.extractor import DoclingExtractor
from recruitment_agent.ingestion.storage import LocalDocumentStorage

logger = structlog.get_logger()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Set up the API with shared runtime settings, database access, and route handlers."""
    resolved_settings = settings or get_settings()
    engine = create_engine(resolved_settings)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = resolved_settings
        app.state.session_factory = session_factory
        yield
        await engine.dispose()

    app = FastAPI(
        title=resolved_settings.app_name,
        version=__version__,
        description="Evidence-grounded recruitment screening API",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.document_storage = LocalDocumentStorage(Path(resolved_settings.upload_directory))
    app.state.document_extractor = DoclingExtractor(resolved_settings.extraction_timeout_seconds)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))[:64]
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled_request_error", request_id=request_id)
            response = JSONResponse(
                status_code=500,
                content={
                    "error": {
                        "code": "internal_error",
                        "message": "An unexpected error occurred",
                        "request_id": request_id,
                    }
                },
            )
        response.headers["X-Request-ID"] = request_id
        return response

    app.include_router(router, prefix=resolved_settings.api_prefix)
    app.include_router(analytics_router, prefix=resolved_settings.api_prefix)
    app.include_router(authentication_router, prefix=resolved_settings.api_prefix)
    app.include_router(candidates_router, prefix=resolved_settings.api_prefix)
    app.include_router(jobs_router, prefix=resolved_settings.api_prefix)
    app.include_router(screening_router, prefix=resolved_settings.api_prefix)
    app.include_router(settings_router, prefix=resolved_settings.api_prefix)
    app.include_router(uploads_router, prefix=resolved_settings.api_prefix)
    return app


app = create_app()
