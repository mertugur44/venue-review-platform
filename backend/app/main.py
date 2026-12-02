from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.assistant.router import router as assistant_router
from app.auth import session_router
from app.places import admin_router, public_router


class HealthResponse(BaseModel):
    status: Literal["ok"]


app = FastAPI(title="Mekan Değerlendirme API", version="0.1.0")
app.include_router(public_router)
app.include_router(admin_router)
app.include_router(session_router)
app.include_router(assistant_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.rstrip("/") == "/api/v1/admin/login":
        return JSONResponse(status_code=422, content={"detail": "Invalid login data"})
    return await request_validation_exception_handler(request, exc)


@app.middleware("http")
async def prevent_stale_place_data(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == public_router.prefix or path.startswith((f"{public_router.prefix}/", "/api/v1/admin/")):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
async def health() -> HealthResponse:
    return HealthResponse(status="ok")
