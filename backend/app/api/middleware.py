"""Middleware de solicitud: ids de solicitud/correlación, logs de acceso y escritura de bitácora."""

import logging
import re
import time
import uuid
from datetime import UTC, datetime

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

from app.core.config import get_settings
from app.core.context import correlation_id_var, request_id_var
from app.db.session import SessionLocal
from app.services import audit as audit_svc
from app.services.audit import AuditInfo

log = logging.getLogger("app.access")

_SAFE_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
_MODULE_BY_PREFIX = (
    ("/api/auth", "M01"),
    ("/api/users", "M01"),
    ("/api/roles", "M01"),
    ("/api/sources", "M02"),
    ("/api/stations", "M02"),
    ("/api/variables", "M04"),
    ("/api/observations", "M04"),
    ("/api/dashboard", "M10"),
    ("/api/audit", "M12"),
    ("/api/admin", "M13"),
    ("/api/export", "M11"),
)
_SKIP = ("/api/health", "/api/docs", "/api/openapi.json", "/api/redoc")
_MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


def _module_for(path: str) -> str:
    for prefix, module in _MODULE_BY_PREFIX:
        if path.startswith(prefix):
            return module
    return "SYS"


def _should_record(method: str, status_code: int, info: AuditInfo) -> bool:
    mode = get_settings().audit_reads
    if method in _MUTATING or status_code in (401, 403) or status_code >= 500 or info.force:
        return True
    return mode == "all"


def _outcome(status_code: int, info: AuditInfo) -> str:
    if info.outcome:
        return info.outcome
    if status_code in (401, 403):
        return "denied"
    if status_code >= 400:
        return "failure"
    return "success"


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        rid = uuid.uuid4().hex
        incoming = request.headers.get("x-correlation-id", "")
        cid = incoming if _SAFE_ID.match(incoming) else rid
        t_rid, t_cid = request_id_var.set(rid), correlation_id_var.set(cid)
        info = AuditInfo()
        request.state.audit = info
        started = datetime.now(UTC)
        t0 = time.perf_counter()
        status_code = 500
        error: dict | None = None
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = rid
            response.headers["X-Correlation-ID"] = cid
            return response
        except Exception as exc:
            error = {"type": type(exc).__name__, "message": str(exc)[:500]}
            raise
        finally:
            duration_ms = int((time.perf_counter() - t0) * 1000)
            path = request.url.path
            if path.startswith("/api") and not path.startswith(_SKIP) and request.method != "OPTIONS":
                log.info(
                    "%s %s %s",
                    request.method,
                    path,
                    status_code,
                    extra={
                        "method": request.method,
                        "path": path,
                        "status": status_code,
                        "duration_ms": duration_ms,
                        "user": info.username,
                    },
                )
                if _should_record(request.method, status_code, info):
                    await run_in_threadpool(
                        audit_svc.record,
                        SessionLocal,
                        started_at=started,
                        finished_at=datetime.now(UTC),
                        duration_ms=duration_ms,
                        user_id=info.user_id,
                        username=info.username,
                        role=info.role,
                        module=info.module or _module_for(path),
                        operation=info.operation or f"{request.method} {path}",
                        outcome=_outcome(status_code, info),
                        status_code=status_code,
                        http_method=request.method,
                        path=path,
                        resource_type=info.resource_type,
                        resource_id=info.resource_id,
                        request_id=rid,
                        correlation_id=cid,
                        ip=request.client.host if request.client else None,
                        user_agent=request.headers.get("user-agent"),
                        changes=info.changes,
                        error=error or info.extra_error,
                        note=info.note,
                    )
            request_id_var.reset(t_rid)
            correlation_id_var.reset(t_cid)
