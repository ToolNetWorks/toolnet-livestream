from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from app.api import auth, destinations, health, sessions, sources
from app.adapters.destinations.registry import build_destination_adapters
from app.adapters.sources.registry import build_source_adapters
from app.core.config import Settings
from app.core.exceptions import ToolNetError
from app.core.logging import configure_logging
from app.core.redaction import Redactor
from app.core.security import is_https_request
from app.repositories.session_repository import SessionRepository
from app.services.ffmpeg_engine import FFmpegEngine
from app.services.process_supervisor import ProcessSupervisor
from app.services.source_resolver import MediaProbe, SourceResolver
from app.services.stream_manager import StreamManager
from app.services.stream_monitor import StreamMonitor

logger = logging.getLogger("toolnet.app")
WEB_DIR = Path(__file__).resolve().parent / "web"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, settings: Settings) -> None:
        super().__init__(app)
        self.settings = settings

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault(
            "Permissions-Policy",
            "camera=(), microphone=(), geolocation=(), payment=()",
        )
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; font-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        if request.url.path == "/" or request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        if is_https_request(request, self.settings.trust_proxy):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response


def _redact(request: Request, value: str) -> str:
    redactor = getattr(request.app.state, "redactor", None)
    return redactor.redact(value) if redactor is not None else value


def create_app(
    settings: Settings | None = None,
    *,
    resolver: SourceResolver | None = None,
    engine: FFmpegEngine | None = None,
    repository: SessionRepository | None = None,
    monitor: StreamMonitor | None = None,
    redactor: Redactor | None = None,
    destination_adapters: dict | None = None,
) -> FastAPI:
    app_settings = settings or Settings.from_env()
    app_settings.ensure_dirs()
    configure_logging(app_settings.log_dir)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        supervisor = ProcessSupervisor(app_settings.stop_grace)
        probe = MediaProbe(supervisor, app_settings)
        source_adapters = build_source_adapters(supervisor, app_settings)
        source_resolver = resolver or SourceResolver(source_adapters, probe, app_settings)
        shared_destination_adapters = destination_adapters or build_destination_adapters()
        shared_redactor = redactor or Redactor()
        ffmpeg_engine = engine or FFmpegEngine(supervisor, app_settings, shared_redactor)
        session_repository = repository or SessionRepository(app_settings.data_dir / "sessions.db")
        if hasattr(session_repository, "init"):
            try:
                session_repository.init()
            except Exception:
                logger.exception("Cannot initialize session database")
        stream_monitor = monitor or StreamMonitor()
        manager = StreamManager(
            app_settings,
            source_resolver,
            ffmpeg_engine,
            session_repository,
            stream_monitor,
            shared_redactor,
            shared_destination_adapters,
        )

        app.state.settings = app_settings
        app.state.supervisor = supervisor
        app.state.source_resolver = source_resolver
        app.state.destination_adapters = shared_destination_adapters
        app.state.session_repository = session_repository
        app.state.redactor = shared_redactor
        app.state.stream_manager = manager
        try:
            yield
        finally:
            await manager.shutdown()

    app = FastAPI(
        title="ToolNet Universal Live Restream",
        version=app_settings.app_version,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(SecurityHeadersMiddleware, settings=app_settings)
    app.mount("/static", StaticFiles(directory=WEB_DIR / "static"), name="static")

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(sources.router)
    app.include_router(destinations.router)
    app.include_router(sessions.router)

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(
            WEB_DIR / "templates" / "index.html",
            media_type="text/html",
            headers={"Cache-Control": "no-store"},
        )

    @app.exception_handler(ToolNetError)
    async def toolnet_error_handler(request: Request, exc: ToolNetError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": _redact(request, str(exc)), "code": exc.code},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = []
        for error in exc.errors():
            errors.append(
                {
                    "loc": list(error.get("loc", [])),
                    "msg": _redact(request, str(error.get("msg", "Dữ liệu không hợp lệ."))),
                    "type": str(error.get("type", "value_error")),
                }
            )
        return JSONResponse(
            status_code=422,
            content={"detail": "Dữ liệu không hợp lệ.", "errors": errors},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": _redact(request, str(exc.detail))},
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error on %s", request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Có lỗi nội bộ. Xem nhật ký service."},
        )

    return app


app = create_app()
