"""Local workspace and authenticated multi-user production service."""

import asyncio
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.access import identity
from app.access import router as access_router
from app.api import router
from app.config import Settings, get_settings
from app.db import Inspection, SessionLocal, engine, init_db, owner
from app.integrations import router as github_router
from app.jobs import maintain, stop_jobs
from app.jobs import router as job_router
from app.models import VERSION
from app.repository import RepositoryInputError, SourceError

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    maintenance = asyncio.create_task(maintain())
    try:
        yield
    finally:
        maintenance.cancel()
        await asyncio.gather(maintenance, return_exceptions=True)
        await stop_jobs()
        engine.dispose()


def within_limit(bucket, limit):
    now = time.monotonic()
    while bucket and now - bucket[0] >= 60:
        bucket.popleft()
    if len(bucket) >= limit:
        return False
    bucket.append(now)
    return True


def error(status, detail, **headers):
    return JSONResponse(
        {"detail": detail}, status, headers={"Cache-Control": "no-store", **headers}
    )


def create_app(settings: Settings) -> FastAPI:
    prod = settings.environment == "production"
    service = FastAPI(
        title=settings.app_name,
        summary="Repository-aware software engineering and DevOps",
        version=VERSION,
        lifespan=lifespan,
        redoc_url=None,
        docs_url=None if prod else "/docs",
    )
    service.include_router(router)
    service.include_router(access_router)
    service.include_router(github_router)
    service.include_router(job_router)
    service.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    hosts = ["localhost", "127.0.0.1"]
    if prod:
        hosts.append(urlsplit(settings.public_origin).hostname)
    else:
        hosts.append("testserver")
    limits, denied = {}, deque()
    workers = asyncio.Semaphore(6)

    @service.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if path in {"/livez", "/readyz"} and request.method == "GET":
            return await call_next(request)
        if prod and (
            request.url.scheme != "https"
            or str(request.base_url).rstrip("/") != settings.public_origin
        ):
            return error(403, "Use the configured HTTPS origin.")
        account = identity(request, settings)
        if account is None:
            if not within_limit(denied, 20):
                return error(429, "Too many sign-in attempts.", **{"Retry-After": "60"})
            return error(
                401,
                "Authentication required.",
                **{"WWW-Authenticate": 'Basic realm="NexPilot", charset="UTF-8"'},
            )
        uid, request.state.username = account
        request.state.managed = bool(settings.workspace_password)
        calls, expensive, probes = limits.setdefault(uid, (deque(), deque(), deque()))
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return error(403, "Use the workspace origin.")
        if request.headers.get("sec-fetch-site") == "cross-site" and path.startswith("/api/"):
            return error(403, "Use the workspace origin.")
        if path.startswith("/api/"):
            if not within_limit(calls, settings.request_limit):
                return error(429, "Workspace busy. Retry shortly.", **{"Retry-After": "60"})
            if request.method == "POST" and not within_limit(expensive, 30):
                return error(429, "Too many requests. Retry shortly.", **{"Retry-After": "60"})
            if path.endswith("/test") and not within_limit(probes, 8):
                return error(429, "Too many connection tests.", **{"Retry-After": "60"})
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if (
                request.method != "DELETE"
                and request.headers.get("content-type", "").split(";")[0].strip().lower()
                != "application/json"
            ):
                return error(415, "Send JSON.")
            limit = 4096 if path.startswith("/api/v1/settings/") else 320000
            if path == "/api/v1/repositories/folder":
                limit = 2_000_000
            if request.headers.get("transfer-encoding") or (
                request.method != "DELETE" and "content-length" not in request.headers
            ):
                return error(411, "Send a known content length.")
            length = request.headers.get("content-length", "0")
            if not length.isdecimal() or len(length) > 9 or int(length) > limit:
                return error(413, "Request exceeds the size limit.")
            try:
                async with asyncio.timeout(10):
                    body = await request.body()
                if len(body) > limit or len(body) != int(length):
                    return error(413, "Invalid request size.")
            except TimeoutError:
                return error(408, "Request timed out.")
        if workers.locked() and request.method == "POST":
            return error(503, "Workspace busy.", **{"Retry-After": "5"})
        marker = owner.set(uid)
        try:
            if request.method == "POST":
                async with workers:
                    response = await call_next(request)
            else:
                response = await call_next(request)
        finally:
            owner.reset(marker)
        if path == "/" or path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; object-src 'none'; base-uri 'none'; "
                "frame-ancestors 'none'; form-action 'self'"
            )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if prod:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    service.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @service.exception_handler(RequestValidationError)
    async def invalid(_: Request, exc: RequestValidationError):
        # FastAPI's default validation response includes submitted values.
        fields = {
            "task",
            "context",
            "repository_url",
            "question",
            "path",
            "provider",
            "api_key",
            "account_id",
        }
        field = next(
            (str(part) for item in exc.errors() for part in item["loc"] if part in fields), None
        )
        return error(422, f"Invalid {field.replace('_', ' ')}." if field else "Invalid request.")

    @service.exception_handler(RepositoryInputError)
    async def bad_repository(_: Request, exc: RepositoryInputError):
        return error(422, str(exc))

    @service.exception_handler(SourceError)
    async def unavailable(_: Request, exc: SourceError):
        return error(exc.status, str(exc))

    @service.exception_handler(SQLAlchemyError)
    async def db_error(_: Request, exc: SQLAlchemyError):
        return error(503, "Workspace storage is unavailable.")

    @service.get("/livez", include_in_schema=False)
    def live():
        return {"status": "ok"}

    @service.get("/readyz", include_in_schema=False)
    def ready():
        with SessionLocal() as session:
            session.execute(select(Inspection.id).limit(1))
        return {"status": "ready"}

    @service.get("/", response_class=HTMLResponse, include_in_schema=False)
    def dashboard() -> HTMLResponse:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        if prod:
            html = html.replace('href="/docs"', 'href="/openapi.json"').replace(
                "Local workspace", "Private workspace"
            )
        return HTMLResponse(html)

    return service


app = create_app(get_settings())
