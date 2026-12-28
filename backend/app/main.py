import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from typing import Literal

from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.assistant.router import router as assistant_router
from app.auth import session_router
from app.editors import router as editors_router
from app.places import admin_router, public_router
from app.rag.indexing import watch_index
from app.runtime import production_mode


# Uvicorn owns its access and error loggers. Attach a handler only to our diagnostics.
for namespace in ("app.assistant", "app.rag.providers.http", "app.rag.providers.llm"):
    diagnostics = logging.getLogger(namespace)
    if not diagnostics.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
        diagnostics.addHandler(handler)
    diagnostics.setLevel(logging.INFO)
    diagnostics.propagate = False


class HealthResponse(BaseModel):
    status: Literal["ok"]


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not (
        production_mode() and os.getenv("RAG_HOSTED_EMBEDDING_BASE_URL", "").strip()
        and os.getenv("RAG_INDEX_WATCH", "1") != "0"
    ):
        yield
        return

    indexer = asyncio.create_task(watch_index())
    try:
        yield
    finally:
        indexer.cancel()
        with suppress(asyncio.CancelledError):
            await indexer


app = FastAPI(title="Mekan Değerlendirme API", version="0.1.0", lifespan=lifespan)
app.include_router(public_router)
app.include_router(admin_router)
app.include_router(session_router)
app.include_router(editors_router)
app.include_router(assistant_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    path = request.url.path.rstrip("/")
    if path == "/api/v1/admin/login":
        return JSONResponse(status_code=422, content={"detail": "Invalid login data"})
    if path == editors_router.prefix or path.startswith(f"{editors_router.prefix}/"):
        return JSONResponse(status_code=422, content={"detail": "Invalid editor account data"})
    return await request_validation_exception_handler(request, exc)


def _security_headers(response: Response) -> Response:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if production_mode():
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        response.headers["Content-Security-Policy"] = "default-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    return response


@app.middleware("http")
async def production_hardening(request: Request, call_next):
    path = request.url.path
    if production_mode() and (
        path == "/openapi.json" or path == "/redoc" or path == "/docs" or path.startswith("/docs/")
    ):
        return _security_headers(Response(status_code=404))

    response = await call_next(request)
    if path == public_router.prefix or path.startswith((f"{public_router.prefix}/", "/api/v1/admin/")):
        if "ETag" not in response.headers:
            response.headers["Cache-Control"] = "no-store"
    if path.startswith("/api/"):
        response.headers["X-Robots-Tag"] = "noindex"
    return _security_headers(response)


@app.get("/health")
async def health() -> HealthResponse:
    return HealthResponse(status="ok")
