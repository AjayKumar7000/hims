"""HIMS API entry point.  Run:  uvicorn app.main:app --reload"""
from __future__ import annotations

import logging
import secrets
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import admin, auth, clinical
from app.core.config import get_settings
from app.core.deps import CSRF_COOKIE
from app.core.logging import setup_logging

log = logging.getLogger("hims")

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_EXEMPT = {"/api/public/health"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    s.check_production_secrets()
    if s.ocr_worker_mode == "embedded":
        from app.workers.ocr_worker import start_embedded, stop_embedded

        start_embedded()
        yield
        stop_embedded()
    else:
        yield


def create_app() -> FastAPI:
    s = get_settings()
    setup_logging()
    app = FastAPI(
        title="HIMS API",
        version="1.0.0",
        lifespan=lifespan,
        # Interactive API docs only outside production.
        docs_url=None if s.is_production else "/api/docs",
        redoc_url=None,
        openapi_url=None if s.is_production else "/api/openapi.json",
    )

    if s.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "X-CSRF-Token"],
        )

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):
        started = time.monotonic()
        # CSRF: double-submit cookie. Every state-changing request must send the
        # X-CSRF-Token header equal to the hims_csrf cookie.
        if request.method not in SAFE_METHODS and request.url.path.startswith("/api") \
                and request.url.path not in CSRF_EXEMPT:
            cookie = request.cookies.get(CSRF_COOKIE)
            header = request.headers.get("x-csrf-token")
            if not cookie or not header or not secrets.compare_digest(cookie, header):
                return JSONResponse({"detail": "Security check failed. Please reload the page."}, status_code=403)

        response = await call_next(request)

        if not request.cookies.get(CSRF_COOKIE):
            response.set_cookie(CSRF_COOKIE, secrets.token_urlsafe(32), path="/", secure=s.cookie_secure,
                                httponly=False, samesite="strict", domain=s.cookie_domain)
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "no-referrer")
        h.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        h.setdefault("Content-Security-Policy",
                     "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
                     "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; "
                     "form-action 'self'")
        if s.cookie_secure:
            h.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
        if request.url.path.startswith("/api") and "cache-control" not in h:
            h["Cache-Control"] = "no-store"
        # Log method, route template and status only — never the query string or body.
        route = request.scope.get("route")
        log.info("%s %s %s %dms", request.method, getattr(route, "path", "?"), response.status_code,
                 int((time.monotonic() - started) * 1000))
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError):
        # Return friendly field messages without echoing submitted values back.
        errors = []
        for e in exc.errors():
            loc = ".".join(str(x) for x in e.get("loc", []) if x not in ("body", "query", "path"))
            msg = str(e.get("msg", "Invalid value")).removeprefix("Value error, ")
            errors.append({"field": loc, "message": msg})
        return JSONResponse({"detail": errors[0]["message"] if errors else "Invalid input.", "errors": errors},
                            status_code=422)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        if isinstance(exc, HTTPException):
            raise exc
        log.exception("Unhandled error on %s", getattr(request.scope.get("route"), "path", "?"))
        return JSONResponse({"detail": "Something went wrong. Please try again."}, status_code=500)

    app.include_router(auth.router)
    app.include_router(admin.router)
    app.include_router(clinical.router)
    app.include_router(clinical.public_router)
    return app


app = create_app()
