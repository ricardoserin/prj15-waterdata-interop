"""Aplicación FastAPI. Documentación OpenAPI en /api/docs."""

import logging

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import __version__
from app.api.middleware import RequestContextMiddleware
from app.api.routers import admin, alerts, audit, auth, catalog, dashboard, eda, exports, ingest, llm, ml, preferences, reports, system, users
from app.core.config import get_settings
from app.core.logging import configure_logging

settings = get_settings()
configure_logging(settings.log_level)
log = logging.getLogger(__name__)

app = FastAPI(
    title="Interop Ambiental — API",
    version=__version__,
    description=(
        "PRJ-15 · Infraestructura interoperable de datos ambientales con IA explicable.\n\n"
        "Autenticación: `POST /api/auth/login` devuelve un token de acceso (Bearer, 15 min) y fija un refresh "
        "en cookie httpOnly. Cada respuesta incluye `X-Request-ID` y `X-Correlation-ID`."
    ),
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "X-Correlation-ID"],
    expose_headers=["X-Request-ID", "X-Correlation-ID", "Content-Disposition"],
)


@app.exception_handler(StarletteHTTPException)
async def _http_exc(request: Request, exc: StarletteHTTPException):
    info = getattr(request.state, "audit", None)
    if info is not None and exc.status_code >= 400:
        info.extra_error = info.extra_error or {
            "status": exc.status_code,
            "detail": exc.detail if isinstance(exc.detail, (str, list)) else str(exc.detail),
        }
    return await http_exception_handler(request, exc)


@app.exception_handler(RequestValidationError)
async def _validation_exc(request: Request, exc: RequestValidationError):
    info = getattr(request.state, "audit", None)
    if info is not None:
        info.extra_error = {"status": 422, "fields": [".".join(str(p) for p in e.get("loc", ())) for e in exc.errors()][:20]}
    return await request_validation_exception_handler(request, exc)


for r in (system.router, auth.router, users.router, catalog.router, catalog.data_router, dashboard.router, eda.router, ingest.router, llm.router, ml.router, audit.router, preferences.router, alerts.router, admin.router, exports.router, reports.router):
    app.include_router(r, prefix="/api")
